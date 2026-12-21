/* Browser-only ODO row detector. It returns geometry; OCR remains Tesseract.js. */
(() => {
  'use strict';
  function components(image, polarity) {
    const {data,width,height}=image, size=width*height, mask=new Uint8Array(size), seen=new Uint8Array(size);
    for(let i=0,j=0;i<size;i++,j+=4){const y=(data[j]*0.299+data[j+1]*0.587+data[j+2]*0.114);mask[i]=polarity==='light'?y>168:y<88;}
    const result=[], stack=[];
    for(let seed=0;seed<size;seed++){
      if(!mask[seed]||seen[seed])continue;seen[seed]=1;stack.length=0;stack.push(seed);
      let minX=width,minY=height,maxX=0,maxY=0,area=0;
      while(stack.length){const p=stack.pop(),x=p%width,y=(p/width)|0;area++;if(x<minX)minX=x;if(x>maxX)maxX=x;if(y<minY)minY=y;if(y>maxY)maxY=y;
        for(const n of [p-1,p+1,p-width,p+width]){if(n<0||n>=size)continue;const nx=n%width,ny=(n/width)|0;if(Math.abs(nx-x)+Math.abs(ny-y)!==1)continue;if(mask[n]&&!seen[n]){seen[n]=1;stack.push(n);}}
      }
      const w=maxX-minX+1,h=maxY-minY+1,aspect=w/h;
      if(area>=24&&h>=8&&h<=Math.min(140,height*.45)&&w>=3&&w<=Math.min(100,width*.18)&&aspect>=.12&&aspect<=1.15)
        result.push({x:minX,y:minY,w,h,cx:(minX+maxX)/2,cy:(minY+maxY)/2,area,polarity});
    }
    return result;
  }
  function fit(items){const n=items.length,mx=items.reduce((s,p)=>s+p.cx,0)/n,my=items.reduce((s,p)=>s+p.cy,0)/n;let xx=0,xy=0;for(const p of items){xx+=(p.cx-mx)**2;xy+=(p.cx-mx)*(p.cy-my);}const slope=xx?xy/xx:0,angle=Math.atan(slope),residual=Math.sqrt(items.reduce((s,p)=>s+(p.cy-(my+slope*(p.cx-mx)))**2,0)/n);return{mx,my,slope,angle,residual};}
  function detect(image){
    const light=components(image,'light'),dark=components(image,'dark'),pools=[light,dark],candidates=[];
    // Evaluate local runs of five or six glyph components. Reject speedometer tick labels
    // using row straightness, consistent height/gaps and a lower-dial position prior.
    for(const all of pools)for(let start=0;start<all.length;start++)for(const count of [5,6]){
      if(start+count>all.length)continue;const row=all.slice(start,start+count),heights=row.map(p=>p.h),median=[...heights].sort((a,b)=>a-b)[count>>1];
      if(row.some(p=>p.h<median*.62||p.h>median*1.48))continue;
      const f=fit(row),angleDeg=f.angle*180/Math.PI;if(Math.abs(angleDeg)>32||f.residual>median*.24)continue;
      const gaps=[];for(let i=1;i<count;i++){const dx=row[i].cx-row[i-1].cx,dy=row[i].cy-row[i-1].cy,g=dx*Math.cos(f.angle)+dy*Math.sin(f.angle);gaps.push(g);}
      const mean=gaps.reduce((a,b)=>a+b,0)/gaps.length;if(mean<median*.35||mean>median*1.9||gaps.some(g=>Math.abs(g-mean)>mean*.55))continue;
      const heightCV=Math.sqrt(heights.reduce((s,h)=>s+(h-median)**2,0)/count)/median;
      const gapCV=Math.sqrt(gaps.reduce((s,g)=>s+(g-mean)**2,0)/gaps.length)/mean;
      const yNorm=f.my/image.height,score=count*5-heightCV*12-gapCV*8-f.residual/median*20-Math.abs(yNorm-.68)*8;
      candidates.push({row,fit:f,angle:angleDeg,score,median,gap:mean});
    }
    // Fraction wheel often uses the opposite ink/background polarity. Attach a
    // rightmost contrasting component only when it continues the same fitted row.
    for(const base of [...candidates])if(base.row.length===5){
      const end=base.row[4],angle=base.fit.angle,project=p=>p.cx*Math.cos(angle)+p.cy*Math.sin(angle),lastProjection=project(end);
      const opposite=(end.polarity==='light'?dark:light).filter(p=>project(p)>lastProjection+base.median*.35&&p.h>=base.median*.6&&p.h<=base.median*1.5)
        .map(p=>({p,gap:project(p)-lastProjection,residual:Math.abs(p.cy-(base.fit.my+base.fit.slope*(p.cx-base.fit.mx)))}))
        .filter(x=>x.gap>=base.gap*.45&&x.gap<=base.gap*1.75&&x.residual<base.median*.28).sort((a,b)=>a.gap-b.gap);
      if(opposite.length){const p=opposite[0].p;candidates.push({...base,row:[...base.row,p],score:base.score+4});}
    }
    // Fallback for legitimate rows whose glyph boxes touch/overlap after skew.
    if(!candidates.length)for(const pool of pools)for(let i=0;i+4<pool.length;i++){
      const row=pool.slice(i,i+5),hs=row.map(p=>p.h),mid=[...hs].sort((a,b)=>a-b)[2],f=fit(row),deg=f.angle*180/Math.PI;
      if(Math.abs(deg)<=32&&f.residual<=mid*.4&&hs.every(h=>h>=mid*.55&&h<=mid*1.6))candidates.push({row,fit:f,angle:deg,score:10-f.residual,median:mid,gap:mid});
    }
    candidates.sort((a,b)=>b.score-a.score);return candidates[0]||null;
  }
  function straighten(source, found){
    const points=found.row,angle=found.fit.angle,x0=Math.min(...points.map(p=>p.x)),x1=Math.max(...points.map(p=>p.x+p.w));
    const padX=found.median*.55,padY=found.median*.5,cx=(x0+x1)/2,cy=found.fit.my;
    const w=Math.ceil(x1-x0+padX*2),h=Math.ceil(found.median+padY*2),out=document.createElement('canvas');out.width=Math.max(1,w);out.height=Math.max(1,h);
    const c=out.getContext('2d',{willReadFrequently:true});c.fillStyle='#808080';c.fillRect(0,0,w,h);c.translate(w/2,h/2);c.rotate(-angle);c.drawImage(source,-cx,-cy);
    const main=found.row.slice(0,5),last=found.row[5];
    if(last&&main.every(p=>p.polarity===main[0].polarity)&&last.polarity!==main[0].polarity){
      const project=p=>p.cx*Math.cos(angle)+p.cy*Math.sin(angle),p4=project(found.row[4]),p5=project(last),min=Math.min(...found.row.map(project))-padX;
      out.odoSplitX=(p4+p5)/2-min;
    }
    return out;
  }
  window.OdoVision={components,detect,straighten};
})();
