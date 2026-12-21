const fs=require('node:fs');
const vm=require('node:vm');
global.window={};
vm.runInThisContext(fs.readFileSync('public/odo-vision.js','utf8'),{filename:'odo-vision.js'});
function image(angleDeg){
  const width=420,height=400,data=new Uint8ClampedArray(width*height*4);data.fill(128);
  const angle=angleDeg*Math.PI/180,step=39,boxW=23,boxH=54,startX=80,startY=angleDeg<0?180:45;
  for(let i=0;i<6;i++){
    const cx=startX+i*step*Math.cos(angle),cy=startY+i*step*Math.sin(angle);
    // Glyph-like white rectangles isolated on a neutral test canvas.
    for(let y=Math.floor(cy-boxH/2);y<Math.ceil(cy+boxH/2);y++)for(let x=Math.floor(cx-boxW/2);x<Math.ceil(cx+boxW/2);x++){
      if(x<0||x>=width||y<0||y>=height)continue;const p=(y*width+x)*4;data[p]=245;data[p+1]=245;data[p+2]=245;data[p+3]=255;
    }
  }
  return{width,height,data};
}
for(const expected of [-30,-20,0,20,30]){
  const result=window.OdoVision.detect(image(expected));
  if(!result)throw new Error('did not detect row at '+expected+' degrees');
  if(Math.abs(result.angle-expected)>2)throw new Error(`angle ${expected}: got ${result.angle}`);
}
if(window.OdoVision.detect({width:120,height:120,data:new Uint8ClampedArray(120*120*4).fill(128)}))throw new Error('false positive on blank image');
console.log('ODO detector synthetic geometry: five angles and blank-image negative passed');
