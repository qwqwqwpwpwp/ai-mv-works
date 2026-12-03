"use strict";
// Atlas coordinates and tuning values come from shots.REVIEW. All drawing is deterministic per frame.
const query=new URLSearchParams(location.search);
const W=+query.get("w"),H=+query.get("h"),tau=Math.PI*2;
const clamp=x=>Math.max(0,Math.min(1,x)), smooth=x=>(x=clamp(x),x*x*(3-2*x));
const hash=n=>{const v=Math.sin(n*127.1+311.7)*43758.5453;return v-Math.floor(v)};
const canvas=()=>Object.assign(document.createElement("canvas"),{width:W,height:H});
const vertex=`#version 300 es
out vec2 uv;void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);uv=vec2(p.x,1.-p.y);gl_Position=vec4(p*2.-1.,0,1);}`;
const library=`
precision highp float;
in vec2 uv;out vec4 outColor;
uniform sampler2D base,alt,third,marks;
uniform float t, dur, clock;
uniform vec2 pixel;
float sat(float x){return clamp(x,0.,1.);}
float rnd(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.545);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(rnd(i),rnd(i+vec2(1,0)),f.x),mix(rnd(i+vec2(0,1)),rnd(i+1.),f.x),f.y);}
float blob(vec2 p,vec2 r){vec2 d=p/r;return exp(-dot(d,d));}
vec2 turn(vec2 d,float a){return mat2(cos(a),-sin(a),sin(a),cos(a))*d;}
vec3 pic(sampler2D tex,vec2 q){return texture(tex,clamp(q,.001,.999)).rgb;}
`;
const scenes={
 S01:`float edge=pow(abs(q.x-.50)*2.,4.);q.y+=edge*pixel.y*edgePx*sin(t*candleHz*6.283+q.x*7.);
 float curl=1.-smoothstep(0.,curlDuration,t);q.x+=curl*.014*sin(q.y*3.14)*smoothstep(.63,1.,q.x);
 c=pic(base,q);float candle=.016*sin(t*candleHz*6.283)+.008*sin(t*11.);c*=1.+candle*(.4+edge);
 float u=(t-sweepDelay)/sweepDuration;float band=exp(-pow((q.x-ii.x+(q.y-ii.y)*.42-(u-.5)*.35)/.017,2.));
 float gold=smoothstep(.05,.26,c.r-c.b)*smoothstep(.37,.73,c.r);
 c+=vec3(.48,.34,.14)*band*gold*blob(q-ii,vec2(.076,.17))*step(0.,u)*step(u,1.);
 c*=1.-.22*curl*smoothstep(.7,1.,q.x);`,
 S02:`q=(q-tip)/mix(1.,push,smoothstep(0.,dur,t))+tip;c=pic(base,q);
 vec2 dp=(q-tip)*vec2(1.77,1.);float dist=length(dp);
 float region=(1.-smoothstep(tip.y-.006,tip.y+.10,q.y))*(1.-smoothstep(tip.x,tip.x+.032,q.x));
 float bright=smoothstep(.12,.58,max(c.b,c.g));float show=1.-smoothstep(max(0.,t-burnDuration)/grow*1.28-.055,max(0.,t-burnDuration)/grow*1.28+.055,dist);
 c=mix(c,c*(.14+.86*show),region*bright);
 float pulse=.70+.30*cos(6.283*t*pulseHz);
 c+=vec3(.28,.50,.65)*blob(dp,vec2(.035))*pulse;
 if(t<burnDuration){float field=q.x*.68+(1.-q.y)*.17+.15*noise(q*14.)+.035*noise(q*60.);
 float front=mix(-.09,1.10,smoothstep(0.,burnDuration,t));float d=front-field;
 vec3 book=pic(alt,q);c=mix(book,c,smoothstep(-.014,.014,d));c+=vec3(.85,.36,.07)*exp(-abs(d)*77.);}`,
 S03b:`q=(q-.5)/mix(1.,push,smoothstep(0.,dur,t))+.5;c=pic(base,q);`,
 S03:`q=(q-.5)/mix(1.,push,smoothstep(0.,dur,t))+.5;c=pic(base,q);
 float u=sat((t-(dur-trailDuration))/trailDuration);float f=sin(3.14159*sat((t-(dur-chromaDuration))/chromaDuration));
 c.r=pic(base,q+vec2(.0035*f,0)).r;c.b=pic(base,q-vec2(.0035*f,0)).b;
 float tail=exp(-abs(q.y-.417)*260.)*exp(-abs(q.x-(.31-.42*u))*12.);
 c+=vec3(.42,.62,.85)*tail*sin(u*3.14159);`,
 S04:`float u=sat(t/dur);vec2 wide=(q-horizon)*vec2(1.777,1.);float speed=.12*u+.88*u*u;
 vec2 sky=vec2(.235,.51)+(q-.5)*vec2(.45,.55)*(1.-speed*.55);
 c=pic(alt,sky)*vec3(.43,.55,.71)+vec3(.035,.054,.072);
 c+=vec3(.14,.21,.29)*exp(-length(wide)*5.5);
 if(t>=dur-crystalFrames/60.) c=pic(base,q);
 float f=sin(3.14159*sat((t-dur+flashDuration)/flashDuration));
 c=mix(c,vec3(.96,.976,1.),.90*f*f);`,
 S09:`q=(q-face)/mix(1.,push,smoothstep(0.,dur,t))+face;c=pic(base,q);
 float fl=.48+.28*sin(t*candleHz*6.283)+.21*sin(t*3.87+.6);
 c+=vec3(.98,.55,.23)*blob(q-face,vec2(.37,.45))*candleGain*fl;`,
 S17:`vec2 v=(q-vortex)/radius;float r=length(v);float wt=1.-smoothstep(.68,1.,r);
 q=vortex+turn(v,angle*smoothstep(0.,dur,t)*wt)*radius;c=pic(base,q);
 float red=smoothstep(.035,.24,c.r-c.g);c.r*=1.-.36*red;c.b+=.098*red;`,
 S19:`q=(q-vec2(.60,.43))/mix(1.,push,smoothstep(0.,dur,t))+vec2(.60,.43);c=pic(base,q);
 float bg=(1.-smoothstep(.0,.31,abs(q.x-.14)))*smoothstep(.03,.25,c.r-c.g);c.r*=1.-.27*bg;c.b+=.08*bg;`,
 S21:`vec2 line=beamEnd-beamStart;float u=sat(dot(q-beamStart,line)/dot(line,line));
 float off=length((q-(beamStart+u*line))*vec2(1.,.5625));float tip=sat(t/duration);
 vec3 orig=pic(base,q);vec2 normal=normalize(vec2(-line.y,line.x));float mask=(1.-smoothstep(.003,.012,off))*(1.-smoothstep(u-.015,u+.015,tip));
 c=mix(orig,(pic(base,q+normal*.017)+pic(base,q-normal*.017))*.5,mask);
 float on=smoothstep(u-.016,u+.016,tip);c+=vec3(.23,.42,.64)*exp(-off*210.)*on;
 c+=vec3(.48,.61,.72)*blob(q-mix(beamStart,beamEnd,tip),vec2(.050,.069))*exp(-max(0.,t-duration)*8.);`,
 S31:`q=(q-pupil)/mix(1.,push,smoothstep(0.,dur,t))+pupil;
 vec2 v=(q-pupil)/pupilRadius;float gate=1.-smoothstep(.77,1.,length(v));
 vec2 shift=vec2(.003*sin(v.y*5.+t*flow*3.),.004*sin(t*flow*4.+v.x))*gate;
 c=pic(base,q+shift);float plume=exp(-pow((v.x-.20*sin(v.y*4.+t*flow*3.))/.35,2.));
 float flick=noise(vec2(v.x*4.,v.y*3.+t*flow));c+=vec3(.06,.42,.76)*gate*plume*(.36+flick);
 float lidY=lidPeak.y-lidCurve*pow(q.x-lidPeak.x,2.);
 float span=smoothstep(lidSpan.x,lidSpan.x+.06,q.x)*(1.-smoothstep(lidSpan.y-.06,lidSpan.y,q.x));
 float rise=smoothstep(wellDelay,wellDelay+wellRise,t),dry=1.-.8*smoothstep(dryAt,dryAt+dryDuration,t);
 float thick=well*rise*dry*span,d=lidY-q.y;
 float film=smoothstep(-.0008,.0012,d)*(1.-smoothstep(thick*.75,thick+.0008,d))*step(.0004,thick);
 float lift=(thick-d)*.85;
 vec3 refr=vec3(pic(base,q+vec2(.0007,-lift)).r,pic(base,q+vec2(0.,-lift)).g,pic(base,q+vec2(-.0007,-lift)).b);
 c=mix(c,refr*1.05+vec3(.015,.05,.10),film*.9);
 float fl=noise(vec2(q.x*38.,t*flow*2.));
 float fl2=noise(vec2(q.x*90.,t*flow*3.+7.));float broken=smoothstep(.35,.75,fl2);
 c+=vec3(.62,.80,1.)*exp(-pow((d-thick*.62)/.0008,2.))*film*broken*(.22+.40*fl)*rise*dry;
 float gx=glint.x+glint.y*sin(t*.9);vec2 gp=vec2(gx,lidPeak.y-lidCurve*pow(gx-lidPeak.x,2.)-well*rise*dry*.6);
 c+=vec3(.86,.93,1.)*blob(q-gp,vec2(.0045,.0022))*.55*rise*dry*(.6+.4*fl);`,
 S40:`c=pic(base,q);`,
 S54:`vec2 d=q-center;float a=atan(d.y,d.x*1.777);float sector=floor((a+3.14159)/6.28318*sectors);
 float delay=mod(sector*5.,sectors)*stagger;float u=smoothstep(delay,dur*.86+delay*.44,t);
 vec3 opened=pic(base,q);vec3 bud=pic(alt,q);vec3 halfOpen=pic(third,q);
 c=mix(mix(bud,halfOpen,smoothstep(0.,.56,u)),opened,smoothstep(.36,1.,u));`
};
scenes.S10=scenes.S09;
function program(gl,v,f){const p=gl.createProgram();for(const [type,src] of [[gl.VERTEX_SHADER,v],[gl.FRAGMENT_SHADER,f]]){const sh=gl.createShader(type);gl.shaderSource(sh,src);gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));gl.attachShader(p,sh)}gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));return p}
function constants(o){return Object.entries(o).flatMap(([k,v])=>typeof v==="number"?[`const float ${k}=${v.toFixed(7)};`]:Array.isArray(v)&&v.length===2?[`const vec2 ${k}=vec2(${v.map(x=>x.toFixed(7))});`]:[]).join("\n")}
function texture(gl){const tx=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tx);for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,v);return tx}
function line(ctx,pts,col,width,blur=0){ctx.strokeStyle=col;ctx.lineWidth=width;ctx.shadowBlur=blur;ctx.shadowColor=col;ctx.lineCap="round";ctx.beginPath();pts.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.stroke();ctx.shadowBlur=0}
function dot(ctx,x,y,r,color){ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.fill()}
function flecks(ctx,n,t,kind){for(let i=0;i<n;i++){const phase=hash(i+92),z=.3+hash(i+47)*.7;
 const x=1920*((hash(i+1)+.055*Math.sin(t*.31+i)-t*.014*z+2)%1),y=1080*((phase+t*(kind==="dust"?-.023:.082)*z+4)%1);
 ctx.save();ctx.translate(x,y);ctx.rotate(i+t*.65);ctx.fillStyle=kind==="petal"?"rgba(216,113,62,.59)":kind==="dust"?"rgba(255,213,151,.39)":"rgba(226,239,249,.54)";
 ctx.beginPath();ctx.ellipse(0,0,(kind==="petal"?13:3)*z,(kind==="petal"?4:2)*z,0,0,tau);ctx.fill();ctx.restore()}}
function paint(ctx,id,p,t,d,all){
 const xy=v=>[v[0]*1920,v[1]*1080], type=all.typewriter;
 ctx.clearRect(0,0,1920,1080);
 if(id==="S01"||id==="S02"&&t<p.burnDuration){
 const b=all.S01,elapsed=id==="S01"?t:100, n=Math.floor(Math.max(0,elapsed-b.typeDelay)*60/type.framesPerGlyph);
 ctx.save();if(id==="S02")ctx.globalAlpha=1-smooth(t/p.burnDuration);
 const [x,y]=xy(b.textAt);ctx.font=type.size+"px ReviewSerif";ctx.fillStyle="#443024";
 const s=b.text.slice(0,n);ctx.fillText(s,x,y);if(n>=b.text.length&&Math.cos(elapsed*tau*type.cursorHz)>0)ctx.fillRect(x+ctx.measureText(s).width+5,y-type.size*.81,2.5,type.size*.92);ctx.restore()}
 if(id==="S02"){flecks(ctx,p.snow[0],t,"snow");flecks(ctx,p.snow[1],t*2.15+19,"snow");
 if(t<p.burnDuration){const u=t/p.burnDuration;for(let i=0;i<p.embers;i++){const y=hash(i+61)*1080,x=(u*1.38-.22-(1-y/1080)*.21+hash(i+88)*.095)*1920;dot(ctx,x,y-u*47,1+hash(i+13)*3,"rgba(255,167,67,"+Math.sin(u*Math.PI)*.8+")")}}}
 if(id==="S09"||id==="S10"||id==="S19")flecks(ctx,p.dust,t,"dust");
 if(id==="S17"){const u=smooth((t-p.spiralDelay)/p.spiralDuration),pts=[];for(let i=0;i<=90;i++){const f=u-(90-i)/90*.17;if(f<0)continue;
 const a=f*tau*1.3,r=1-f;pts.push([(p.vortex[0]+.12*r*Math.cos(a)+(p.target[0]-p.vortex[0])*f*f)*1920,(p.vortex[1]+.085*r*Math.sin(a)+(p.target[1]-p.vortex[1])*f*f)*1080])}
 if(pts.length>1){ctx.globalAlpha=Math.sin(Math.PI*u);line(ctx,pts,"#e8aa77",5,15);line(ctx,pts,"#fff1ca",1.8,3);
 const [x,y]=pts.at(-1),prev=pts.at(-2),ang=Math.atan2(y-prev[1],x-prev[0]);ctx.save();ctx.translate(x,y);ctx.rotate(ang);ctx.fillStyle="#fff1cf";ctx.beginPath();ctx.moveTo(8,0);ctx.lineTo(-8,-3.6);ctx.lineTo(-5,0);ctx.lineTo(-8,3.6);ctx.closePath();ctx.fill();ctx.restore();ctx.globalAlpha=1}}
 if(id==="S21"){const u=clamp((t-p.duration)/p.impact);for(let i=0;i<p.sparks;i++){const a=2.1+hash(i)*2.5,r=u*(45+hash(i+92)*210);dot(ctx,Math.min(1902,p.beamEnd[0]*1920)+Math.cos(a)*r,Math.max(14,p.beamEnd[1]*1080)+Math.sin(a)*r+u*u*85,2+2*hash(i+47),"rgba(204,225,255,"+Math.sin(u*Math.PI)+")")}}
 if(id==="S40"){const u=smooth((t-p.delay)/p.crackDuration),origin=xy(p.sole);if(u>0)for(let i=0;i<p.branches;i++){let a=i*tau/p.branches,pts=[origin];for(let j=1;j<=9;j++){let r=j*(17+hash(i+51)*14)*u,th=a+(hash(i*20+j)-.5)*.15;pts.push([origin[0]+r*Math.cos(th),origin[1]+r*Math.sin(th)*.27])}line(ctx,pts,"rgba(207,227,233,.70)",2,3);line(ctx,[pts[4],[pts[5][0]+18*u,pts[5][1]-12*u]],"rgba(199,216,224,.48)",1.4)}}
 if(id==="S54")flecks(ctx,p.petals,t,"petal");
 if(id==="S04"&&t<d-p.crystalFrames/60){const u=smooth((t-d+p.impactLead+p.approach)/p.approach),impact=smooth((t-d+p.impactLead)/(.55*p.impactLead));
 const flash=Math.sin(Math.PI*clamp((t-d+p.flashDuration)/p.flashDuration));
 ctx.save();ctx.translate(p.horizon[0]*1920,p.horizon[1]*1080);let s=(.15+.85*u)*p.silhouetteSize*1080;ctx.scale(s,s);ctx.globalAlpha=u*(1-.88*flash*flash);
 ctx.fillStyle="#202837";ctx.beginPath();ctx.arc(-.014,-.387,.064,0,tau);ctx.fill();ctx.beginPath();ctx.moveTo(-.052,-.329);ctx.bezierCurveTo(-.16,-.26,-.12,-.09,-.20,.08);ctx.lineTo(-.09,.13);ctx.lineTo(-.091,.45);ctx.lineTo(-.123,.485);ctx.lineTo(-.057,.477);ctx.lineTo(.012,.155);ctx.lineTo(.064,.457);ctx.lineTo(.115,.469);ctx.lineTo(.106,.415);ctx.lineTo(.10,.14);ctx.lineTo(.21,.10);ctx.bezierCurveTo(.126,.016,.157,-.195,.046,-.316);ctx.bezierCurveTo(.12,-.250,.18,-.238,.26,-.267);ctx.bezierCurveTo(.17,-.274,.10,-.323,.029,-.365);ctx.closePath();ctx.fill();
 ctx.restore();
 if(impact>0){const x=p.horizon[0]*1920,y=p.horizon[1]*1080;line(ctx,[[x-500*impact,y+90*impact],[x+500*impact,y-90*impact]],"rgba(229,241,255,"+Math.sin(impact*Math.PI/2)+")",3+impact*3,24)}}
}

// The soft masks pin each patch at its perimeter. Neighboring strands have
// staggered phases, and the second patch lets heavier fabric follow the hair.
function motionShaders(cfg) {
 const env=cfg.windEnvelope;
 const vec=(x,y)=>`vec2(${x.toFixed(6)},${y.toFixed(6)})`;
 const wind=(cfg.wind||[]).map(([x,y,rx,ry,dx,dy,hz,phase])=>`{
  vec2 p=(q-${vec(x,y)})/${vec(rx,ry)};
  float mask=1.-smoothstep(.08,1.,length(p));
  float wave=.72*sin(t*${hz*2*Math.PI}+${phase.toFixed(6)}-2.3*p.x+.7*p.y)
            +.28*sin(t*${hz*4.6*Math.PI}+${phase.toFixed(6)}-3.7*p.x);
  shift+=mask*wave*${vec(dx/1920,dy/1080)};
 }`).join("");
 const edge=env ? `smoothstep(0.,${env.edge},t)*(1.-smoothstep(dur-${env.edge},dur,t))` : "0.";
 const lyric=env && cfg.id==="S02" ? `*(.64+.62*smoothstep(${env.lyricRise},${env.lyricSong},clock))` : "";
 const lights=(cfg.light||[]).map(([x,y,rx,ry,r,g,b,start,peak,end])=>`
  c+=vec3(${r}.,${g}.,${b}.)/255.*blob(uv-${vec(x,y)},${vec(rx,ry)})*
   smoothstep(${start.toFixed(6)},${peak.toFixed(6)},clock)*
   (1.-smoothstep(${peak.toFixed(6)},${end.toFixed(6)},clock))*(1.-.48*max(c.r,max(c.g,c.b)));
 `).join("");
 return {lights,wind:`vec2 windy(vec2 q){vec2 shift=vec2(0.);${wind}return q+shift*(${edge})${lyric};}`};
}

async function init(){
 const cfg=await fetch("/__config.json").then(r=>r.json()),id=cfg.id,p=cfg.review[id];
 const gl=canvas().getContext("webgl2",{alpha:false,antialias:false,preserveDrawingBuffer:true});
 if(!gl)throw Error("WebGL2 unavailable");gl.viewport(0,0,W,H);gl.disable(gl.DITHER);
 const font=await new FontFace("ReviewSerif","url(/__font/NotoSerifSC-VF.ttf)").load();document.fonts.add(font);
 const graphics=canvas().getContext("2d");graphics.scale(W/1920,H/1080);
 const motion=motionShaders(cfg);
 const scene=scenes[id].replaceAll("pic(base,q)", "pic(base,windy(q))");
 const body=id==="S04" ? scene.replace("float f=sin", motion.lights+"float f=sin") : scene+motion.lights;
 const fn=program(gl,vertex,"#version 300 es\n"+library+constants(p)+motion.wind+
   "\nvoid main(){vec2 q=uv;vec3 c=vec3(0);"+body+"outColor=vec4(c,1.);}");
 const images=await Promise.all(cfg.images.map(async name=>{const im=new Image();im.src="/stills/"+name+".png";await im.decode();const tx=texture(gl);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,im);return tx}));
 const ink=texture(gl);
 const overlay=program(gl,vertex,`#version 300 es
 precision highp float;in vec2 uv;uniform sampler2D layer;uniform float zoom;uniform vec2 anchor;out vec4 o;void main(){o=texture(layer,(uv-anchor)/zoom+anchor);}`);
 let cloud;
 if(id==="S04")cloud=program(gl,`#version 300 es
 precision highp float;uniform float travel,k,speed,lengthScale,pointSize;uniform vec2 center;out float alpha;out vec2 dir;out float elong;
 float h(float n){return fract(sin(n*127.1+19.)*43758.545);}
 void main(){float i=float(gl_VertexID),z=fract(h(i+41.)-travel);z=.035+z*1.5;
 vec2 pos=center+vec2(h(i+1.)-.5,h(i+2.)-.5)*1.6/z;
 gl_Position=vec4(pos.x*2.-1.,1.-2.*pos.y,0,1);dir=normalize((pos-center)*vec2(1.777,-1.)+vec2(.00001));elong=1.+lengthScale*speed/(.55+z);gl_PointSize=k*clamp(pointSize/z,1.5,10.)*elong;
 alpha=smoothstep(.04,.16,z)*(.30+.57*(1.-min(1.,z)));}`,
 `#version 300 es
 precision highp float;in float alpha;in vec2 dir;in float elong;out vec4 o;void main(){vec2 p=gl_PointCoord-.5;float r=length(vec2(dot(p,dir),dot(p,vec2(-dir.y,dir.x))*elong));o=vec4(.85,.92,1.,alpha*(1.-smoothstep(.14,.5,r)));}`);
 const data=new Uint8Array(W*H*4),rgb=new Uint8Array(W*H*3);
 const loc=(prog,k)=>gl.getUniformLocation(prog,k);
 window.renderFrameRGB=async clock=>{
 const t=clock-cfg.start,d=cfg.end-cfg.start;
 gl.disable(gl.BLEND);gl.useProgram(fn);
 for(let i=0;i<3;i++){gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,images[i]||images[0]);gl.uniform1i(loc(fn,["base","alt","third"][i]),i)}
 gl.uniform1f(loc(fn,"t"),t);gl.uniform1f(loc(fn,"dur"),d);gl.uniform1f(loc(fn,"clock"),clock);gl.uniform2f(loc(fn,"pixel"),1/W,1/H);gl.drawArrays(gl.TRIANGLES,0,3);
 gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);
 if(cloud&&t<d-p.crystalFrames/60){gl.useProgram(cloud);gl.uniform1f(loc(cloud,"travel"),p.nearSpeed*t+p.acceleration*t*t/(2*d));gl.uniform1f(loc(cloud,"k"),W/1920);gl.uniform1f(loc(cloud,"pointSize"),p.pointSize);gl.uniform1f(loc(cloud,"speed"),t/d);gl.uniform1f(loc(cloud,"lengthScale"),p.streakLength);gl.uniform2fv(loc(cloud,"center"),p.horizon);gl.drawArrays(gl.POINTS,0,p.points)}
 paint(graphics,id,p,t,d,cfg.review);gl.useProgram(overlay);
 gl.activeTexture(gl.TEXTURE3);gl.bindTexture(gl.TEXTURE_2D,ink);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,graphics.canvas);gl.uniform1i(loc(overlay,"layer"),3);
 gl.uniform1f(loc(overlay,"zoom"),id==="S31"?1+(p.push-1)*smooth(t/d):1);gl.uniform2fv(loc(overlay,"anchor"),p.pupil||[.5,.5]);gl.drawArrays(gl.TRIANGLES,0,3);
 gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,data);
 let dst=0;for(let y=H-1;y>=0;y--){let src=y*W*4;for(let x=0;x<W;x++){rgb[dst++]=data[src++];rgb[dst++]=data[src++];rgb[dst++]=data[src++];src++}}
 return rgb.toBase64()};
 return "WebGL2 review shots";
}
window.openingReady=init();window.openingReady.catch(()=>{});


