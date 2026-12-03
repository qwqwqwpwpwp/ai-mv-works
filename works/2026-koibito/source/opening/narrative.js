const cfg=await (await fetch('/__config.json')).json();
const make=(w,h)=>Object.assign(document.createElement('canvas'),{width:w,height:h});
const canvas=make(cfg.w,cfg.h), ctx=canvas.getContext('2d',{willReadFrequently:true});
const smooth=x=>(x=Math.max(0,Math.min(1,x)),x*x*(3-2*x));
async function load(name){
  const im=new Image(); im.src='/stills/'+name+'.png'; await im.decode();return im;
}
let draw;
async function setup(){
  if(cfg.kind==='page'){
    const [paper,art]=await Promise.all(['S58','S23'].map(load));
    const w=canvas.width,h=canvas.height, margin=Math.round(.046*w);
    const world=make(w+margin,h+Math.round(margin*h/w)), scene=world.getContext('2d');
    scene.drawImage(paper,.065*paper.width,.006*paper.height,.42*paper.width,.56*paper.height,0,0,world.width,world.height);
    scene.drawImage(art,margin,world.height-h,w,h);
    draw=t=>{
      const u=smooth(t/.60),left=margin*u,top=(world.height-h)*u;
      ctx.drawImage(world,left,top,world.width-left,world.height-top,0,0,w,h);
    };
  }else if(cfg.kind==='hands'){
    const [start,end,hand]=await Promise.all(['memory','smoothed','hand'].map(s=>load('narrative/'+s)));
    const w=canvas.width,h=canvas.height;
    // Restore only the portion behind the departing hand. Keep the wrist and knot registered.
    const back=make(w,h), b=back.getContext('2d');
    b.drawImage(end,0,0,w,h); b.globalCompositeOperation='destination-in';
    const g=b.createLinearGradient(0,h*.376,0,h*.393);
    g.addColorStop(0,'white');g.addColorStop(1,'transparent');b.fillStyle=g;b.fillRect(0,0,w,h);
    draw=t=>{
      const lift=smooth((t-.13)/.75),press=smooth((t-.72)/.62);
      ctx.drawImage(start,0,0,w,h);ctx.drawImage(back,0,0);
      // Register both finger poses toward their intermediate contact point.
      if(press>0){
        // Both drawings share the wrist. Register their thumb tips while blending.
        const lower=make(w,h), l=lower.getContext('2d');
        for(const [im,shift,alpha] of [[start,press,1],[end,press-1,press]]){
          l.globalAlpha=alpha;
          for(let y=0;y<h;y+=2){
            const gain=Math.exp(-((y/h*315-151)**2)/680);
            const mid=w*.51, dx=shift*23*w/560*gain;
            const sy=y/h*im.height, sh=Math.min(2/h*im.height,im.height-sy);
            l.drawImage(im,0,sy,im.width*.51,sh,0,y,mid+dx,2);
            l.drawImage(im,im.width*.51,sy,im.width*.49,sh,mid+dx,y,w-mid-dx,2);
          }
        }
        l.globalCompositeOperation='destination-in';
        const mask=l.createLinearGradient(0,h*.378,0,h*.42);
        mask.addColorStop(0,'transparent');mask.addColorStop(1,'white');l.fillStyle=mask;l.fillRect(0,0,w,h);
        ctx.drawImage(lower,0,0);
      }
      ctx.drawImage(hand,lift*.18*w,-lift*.405*h,w,h);
    };
  }else{
    const [plate,tail]=await Promise.all(['plate','tail'].map(s=>load('narrative/'+s)));
    const glCanvas=make(cfg.w,cfg.h),gl=glCanvas.getContext('webgl2',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true});
    if(!gl)throw Error('WebGL2 unavailable');
    const program=gl.createProgram();
    for(const [type,src] of [[gl.VERTEX_SHADER,`#version 300 es
    in vec2 p;out vec2 uv;uniform float t,shadow;
    void main(){uv=p/vec2(640.,360.);float s=clamp((p.y-158.)/168.,0.,1.);
    float phase=clamp((t-.28*s)/1.35,0.,1.);float wave=pow(sin(3.141593*phase),2.)*pow(s,1.4);
    vec2 q=p+wave*mix(vec2(1.8,-2.8),vec2(.3,1.1),shadow);
    vec2 v=(q-vec2(300.,148.))/vec2(132.,188.);gl_Position=vec4(2.*v.x-1.,1.-2.*v.y,0,1);}`],
    [gl.FRAGMENT_SHADER,`#version 300 es
    precision highp float;in vec2 uv;out vec4 color;uniform sampler2D tex;uniform float shadow,t;
    void main(){vec4 c=texture(tex,uv);float phase=clamp(t/1.63,0.,1.);
    float blur=(texture(tex,uv+vec2(.001,.002)).a+texture(tex,uv-vec2(.001,.002)).a+2.*c.a)/4.;
    float k=shadow>.5?blur*(.22-.12*sin(3.14159*phase)):c.a;
    color=vec4(shadow>.5?vec3(.09,.065,.10)*k:c.rgb*k,k);}`]]){
      const sh=gl.createShader(type);gl.shaderSource(sh,src);gl.compileShader(sh);
      if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));gl.attachShader(program,sh);
    }
    gl.linkProgram(program);gl.useProgram(program);
    const vertices=[];
    for(let y=148;y<336;y+=4)for(let x=300;x<432;x+=4)vertices.push(x,y,x+4,y,x,y+4,x,y+4,x+4,y,x+4,y+4);
    const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(vertices),gl.STATIC_DRAW);
    const loc=gl.getAttribLocation(program,'p');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
    const tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,tail);
    gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
    draw=t=>{
      gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);gl.uniform1f(gl.getUniformLocation(program,'t'),t);
      for(const pass of [1,0]){gl.uniform1f(gl.getUniformLocation(program,'shadow'),pass);gl.drawArrays(gl.TRIANGLES,0,vertices.length/2);}
      ctx.drawImage(plate,900,444,396,564,0,0,cfg.w,cfg.h);ctx.drawImage(glCanvas,0,0);
    };
  }
  return cfg.kind==='tail'?'WebGL2 local cloth mesh':'Canvas 2D';
}
export const ready=setup();
window.renderFrameRGB=t=>{draw(t);const a=ctx.getImageData(0,0,cfg.w,cfg.h).data,b=new Uint8Array(cfg.w*cfg.h*3);
for(let i=0,j=0;i<a.length;i+=4){b[j++]=a[i];b[j++]=a[i+1];b[j++]=a[i+2];}return b.toBase64();};

