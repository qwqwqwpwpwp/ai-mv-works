const query=new URLSearchParams(location.search), w=Number(query.get("w")), h=Number(query.get("h"));
const tau=2*Math.PI, fps=60, clamp=x=>Math.min(1,Math.max(0,x));
function canvas(width=w,height=h){return Object.assign(document.createElement("canvas"),{width,height})}
function ellipse(x,y,rx,ry,a=0,b=tau){return Array.from({length:81},(_,i)=>[x+rx*Math.cos(a+(b-a)*i/80),y+ry*Math.sin(a+(b-a)*i/80)])}
function bezier(a,b,c,d){return Array.from({length:51},(_,i)=>{const t=i/50,u=1-t;return [0,1].map(k=>u**3*a[k]+3*u*u*t*b[k]+3*u*t*t*c[k]+t**3*d[k])})}
const lock=[
 [...bezier([112,107],[111,55],[114,25],[160,23]),...bezier([160,23],[208,24],[210,56],[209,107]).slice(1)],
 [...bezier([128,106],[127,55],[131,41],[160,41]),...bezier([160,41],[188,41],[194,55],[192,106]).slice(1)],
 [[93,108],[226,108],[226,205],[220,214],[100,214],[93,207],[93,108]],
 [...ellipse(160,147,14,14,.61*Math.PI,2.39*Math.PI),[172,184],[148,184],[155.26,160.17]]
];
const ring=[ellipse(160,120,103,94),
 [...bezier([152,123],[114,89],[119,54],[168,54]),...bezier([168,54],[230,60],[218,87],[152,123]).slice(1)],
 ellipse(148,149,19,30),[[79,153],[235,153]],[[221,147],[234,153],[222,158]]];
const cross=[[[160,22],[172,58],[172,95],[202,95],[234,84],[260,111],[231,129],[177,123],[171,184],[160,216],[149,183],[144,124],[90,130],[62,111],[90,89],[146,97],[146,59],[160,22]],ellipse(160,111,61,61),[[160,42],[160,192]],[[87,111],[232,111]]];
function drawPath(ctx,paths,u,lineWidth){
  let left=paths.reduce((s,l)=>s+l.reduce((a,b,i)=>a+(i?Math.hypot(b[0]-l[i-1][0],b[1]-l[i-1][1]):0),0),0)*clamp(u);
  ctx.save();ctx.scale(w/320,h/244);ctx.lineWidth=lineWidth;ctx.strokeStyle="#C9A45C";ctx.lineCap="round";ctx.lineJoin="round";
  for(const path of paths){ctx.beginPath();ctx.moveTo(...path[0]);for(let j=1;j<path.length&&left>0;j++){const a=path[j-1],b=path[j],d=Math.hypot(b[0]-a[0],b[1]-a[1]);if(!d)continue;const p=Math.min(1,left/d);ctx.lineTo(a[0]+(b[0]-a[0])*p,a[1]+(b[1]-a[1])*p);left-=d;}ctx.stroke();if(left<=0)break}
  ctx.restore();
}
function shaders(gl,vs,fs){
 const p=gl.createProgram();
 for(const [src,type] of [[vs,gl.VERTEX_SHADER],[fs,gl.FRAGMENT_SHADER]]){const s=gl.createShader(type);gl.shaderSource(s,"#version 300 es\n"+src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));gl.attachShader(p,s)}
 gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));gl.useProgram(p);return p;
}
function traced(gl,kind){
 const ctx=canvas().getContext("2d"), paths=kind==="lock"?lock:kind==="ring"?ring:cross;
 const p=shaders(gl,"out vec2 uv;void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);uv=vec2(p.x,1.-p.y);gl_Position=vec4(p*2.-1.,0.,1.);}",
 "precision highp float;in vec2 uv;uniform sampler2D mark;uniform vec2 pixel;uniform float glow;out vec4 o;void main(){vec4 c=texture(mark,uv);float g=0.;for(int x=-3;x<=3;x++){for(int y=-3;y<=3;y++){vec2 d=vec2(x,y);g+=texture(mark,uv+d*pixel*2.).a*exp(-dot(d,d)*.26);}}g=min(.49,g*.095*glow);o=vec4(mix(vec3(.94,.76,.38),c.rgb,c.a),max(c.a,g));}");
 gl.uniform2f(gl.getUniformLocation(p,"pixel"),1/w,1/h);
 return t=>{ctx.clearRect(0,0,w,h);drawPath(ctx,paths,Math.round(t*fps)/90,kind==="lock"?3*320/w:3);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,ctx.canvas);gl.uniform1f(gl.getUniformLocation(p,"glow"),clamp((t-1.5)*5));gl.drawArrays(gl.TRIANGLES,0,3)};
}
async function init(){
 const cfg=await fetch("/__config.json").then(r=>r.json()),gl=canvas().getContext("webgl2",{alpha:true,premultipliedAlpha:false,preserveDrawingBuffer:true,antialias:false});
 if(!gl){window.openingError="nowebgl2";throw Error("WebGL2 unavailable")}
 gl.viewport(0,0,w,h);gl.disable(gl.DITHER);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
 gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
 for(const [param,v] of [[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR]])gl.texParameteri(gl.TEXTURE_2D,param,v);
 const paint=traced(gl,cfg.kind);
 const bytes=new Uint8Array(w*h*4), flipped=new Uint8Array(bytes.length);
 window.renderFrameRGB=async t=>{gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);paint(t);gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
  for(let y=0;y<h;y++)flipped.set(bytes.subarray((h-y-1)*w*4,(h-y)*w*4),y*w*4);return flipped.toBase64()};
 return "WebGL2 path renderer";
}
window.openingReady=init();window.openingReady.catch(()=>{});
