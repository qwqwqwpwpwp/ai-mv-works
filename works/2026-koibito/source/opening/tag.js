async function init(){
 const cfg=await fetch("/__config.json").then(r=>r.json());
 const q=new URLSearchParams(location.search),canvas=document.createElement("canvas");
 canvas.width=+q.get("w");canvas.height=+q.get("h");
 const ctx=canvas.getContext("2d",{willReadFrequently:true});
 const [blank,ink]=await Promise.all(cfg.images.map(async path=>{const im=new Image();im.src=path;await im.decode();return im}));
 const {angle,decay,hz,stampDelay,stampDuration,stampScale}=cfg.tag;
 const [w,h]=cfg.paper,[ax,ay]=cfg.pin,[holeX,holeY]=cfg.hole;
 window.renderFrameRGB=async t=>{
  const age=Math.max(0,t),u=Math.max(0,Math.min(1,(age-stampDelay)/stampDuration));
  ctx.clearRect(0,0,canvas.width,canvas.height);ctx.save();
  ctx.translate(ax,ay);ctx.rotate(-angle*Math.PI/180*Math.exp(-decay*age)*Math.cos(2*Math.PI*hz*age));
  ctx.translate(-holeX,-holeY);ctx.drawImage(blank,0,0,w,h);
  if(u>0){ctx.save();ctx.translate(w*.53,h*.53);const scale=1+stampScale*(1-u)*Math.cos(Math.PI*u);
   ctx.scale(scale,scale);ctx.globalAlpha=Math.min(1,u*3);ctx.drawImage(ink,-w*.53,-h*.53,w,h);ctx.restore()}
  ctx.restore();return new Uint8Array(ctx.getImageData(0,0,canvas.width,canvas.height).data.buffer).toBase64();
 };return "Canvas 2D specimen label";
}
window.openingReady=init();window.openingReady.catch(()=>{});
