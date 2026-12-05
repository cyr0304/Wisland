// Translate the small Canvas 2D drawing vocabulary to native QPainter commands.
class SceneCanvas {
constructor() {
  this.commands = [];
  this.stack = [];
  this.path = [];
  this.globalAlpha = 1;
  this.fillStyle = '#000000';
  this.strokeStyle = '#000000';
  this.lineWidth = 1;
  this.lineCap = 'butt';
  this.lineJoin = 'miter';
}
save() {
  this.commands.push(['save']);
  this.stack.push([this.globalAlpha, this.fillStyle, this.strokeStyle, this.lineWidth,
                   this.lineCap, this.lineJoin]);
}
restore() {
  this.commands.push(['restore']);
  [this.globalAlpha, this.fillStyle, this.strokeStyle, this.lineWidth,
   this.lineCap, this.lineJoin] = this.stack.pop();
}
translate(x,y) { this.commands.push(['translate',x,y]); }
rotate(radians) { this.commands.push(['rotate',radians]); }
scale(x,y) { this.commands.push(['scale',x,y]); }
beginPath() { this.path = []; }
moveTo(...args) { this.path.push(['move',...args]); }
lineTo(...args) { this.path.push(['line',...args]); }
quadraticCurveTo(...args) { this.path.push(['quad',...args]); }
bezierCurveTo(...args) { this.path.push(['cubic',...args]); }
rect(...args) { this.path.push(['rect',...args]); }
roundRect(...args) { this.path.push(['round',...args]); }
closePath() { this.path.push(['close']); }
ellipse(x,y,rx,ry,angle,start,end) { this.path.push(['ellipse',x,y,rx,ry,angle,start,end]); }
arc(x,y,r,start,end) { this.ellipse(x,y,r,r,0,start,end); }
fill() { this.commands.push(['fill',this.path.slice(),this.fillStyle,this.globalAlpha]); }
stroke() { this.commands.push(['stroke',this.path.slice(),this.strokeStyle,this.globalAlpha,
                               this.lineWidth,this.lineCap,this.lineJoin]); }
clip() { this.commands.push(['clip',this.path.slice()]); }
fillRect(x,y,w,h) { this.commands.push(['fill',[['rect',x,y,w,h]],this.fillStyle,this.globalAlpha]); }
createLinearGradient(...args) { return this.gradient('linear',args); }
createRadialGradient(...args) { return this.gradient('radial',args); }
gradient(kind,args) {
  const result={kind,args,stops:[]};
  Object.defineProperty(result,'addColorStop',{value:(stop,color)=>result.stops.push([stop,color])});
  return result;
}
}

const motion={matches:false};
const dimensions = {width:390,height:178};
const middle = {x:195,y:86};
const tau = Math.PI * 2;
const clamp = (n,min,max) => Math.max(min,Math.min(max,n));
const mix = (a,b,t) => a+(b-a)*t;
const distance = (a,b) => Math.hypot(a.x-b.x,a.y-b.y);
const seed = i => ((Math.sin(i*91.763+11.5)*43758.5453)%1+1)%1;
const ease = (dt,speed) => 1-Math.exp(-dt*speed);
const labels = {
  planet:'指向行星辨认名称，轻点空白发射彗星。',
  jelly:'按住鼠标或方向键，在深海里自由游动。',
  fish:'按住鼠标或方向键，在浮岛间自由滑翔。',
  fireflies:'移动鼠标点亮萤火，按住随机聚成星座。'
};
const solarCenter={x:185,y:85};
const solarTilt=-.18;
const planetCatalog=[
  {name:'水星', orbit:30, size:3.0, phase:-2.42, speed:.70, color:'#9ca7bb'},
  {name:'金星', orbit:43, size:4.5, phase:.97, speed:.57, color:'#e3bd81'},
  {name:'地球', orbit:56, size:5.0, phase:-1.17, speed:.46, color:'#7aaadc'},
  {name:'火星', orbit:70, size:3.9, phase:2.08, speed:.37, color:'#e28f6d'},
  {name:'木星', orbit:92, size:11.3, phase:.36, speed:.25, color:'#d5aa90'},
  {name:'土星', orbit:111, size:9.6, phase:2.86, speed:.19, color:'#dfc397'},
  {name:'天王星', orbit:137, size:6.6, phase:-1.64, speed:.14, color:'#8dcdd3'},
  {name:'海王星', orbit:166, size:6.5, phase:.99, speed:.10, color:'#879fdf'},
];
const sun=Object.assign({name:'太阳',size:17.5,index:-1,color:'#ffd392'},solarCenter);
const worlds={
  jelly:{width:1160,height:432,speed:192,zones:[
    {x:262,y:173,kind:'kelp',name:'海草浅湾',reach:73},
    {x:502,y:144,kind:'wreck',name:'沉船遗迹',reach:82},
    {x:754,y:304,kind:'reef',name:'荧光珊瑚礁',reach:91},
    {x:1007,y:169,kind:'vents',name:'深海热泉',reach:84},
  ]},
  fish:{width:1160,height:432,speed:221,zones:[
    {x:246,y:177,kind:'grove',name:'折纸树林',reach:73},
    {x:511,y:144,kind:'mill',name:'风车岛',reach:84},
    {x:756,y:303,kind:'crescent',name:'月牙屿',reach:91},
    {x:1011,y:165,kind:'arch',name:'穿云风门',reach:96},
  ]},
};
const exploreKeys={arrowleft:[-1,0],a:[-1,0],arrowright:[1,0],d:[1,0],
  arrowup:[0,-1],w:[0,-1],arrowdown:[0,1],s:[0,1]};
// Landmark sketches for the interaction, without map scale or coordinates.
const constellations = [
  {name:'仙后座', points:[[-75,-22],[-43,23],[-10,-17],[27,17],[74,-30]],
    edges:[[0,1],[1,2],[2,3],[3,4]]},
  {name:'猎户座', points:[[-42,-43],[42,-49],[-20,0],[-1,-5],[20,-9],[-39,45],[39,44]],
    edges:[[0,1],[0,2],[1,4],[2,3],[3,4],[2,5],[4,6],[5,6]]},
  {name:'天鹅座', points:[[12,-49],[3,-13],[-11,20],[-26,50],[-29,-23],[-64,-21],[-77,2],[36,1],[64,17],[78,34]],
    edges:[[0,1],[1,2],[2,3],[1,4],[4,5],[5,6],[1,7],[7,8],[8,9]]},
  {name:'天琴座', points:[[-53,-49],[-26,-9],[30,-19],[56,27],[0,43]],
    edges:[[0,1],[1,2],[2,3],[3,4],[4,1]]},
  {name:'天蝎座', points:[[-77,-47],[-78,-18],[-72,5],[-56,-25],[-31,-11],[-17,11],[-1,31],[23,44],[49,42],[67,20],[72,-2],[57,3]],
    edges:[[0,3],[1,3],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11]]}
];

function drawConstellation(scene) {
  if(!scene.patternsLeft.length)scene.patternsLeft.push(...constellations);
  const choices=scene.patternsLeft.filter(pattern=>pattern!==scene.pattern);
  scene.pattern=choices[Math.floor(Math.random()*choices.length)];
  scene.patternsLeft.splice(scene.patternsLeft.indexOf(scene.pattern),1);
}

function oval(ctx,x,y,rx,ry,color,alpha=1) {
  ctx.globalAlpha=alpha; ctx.fillStyle=color;
  ctx.beginPath(); ctx.ellipse(x,y,rx,ry,0,0,tau); ctx.fill(); ctx.globalAlpha=1;
}
function glow(ctx,x,y,color,r,alpha=1) {
  ctx.globalAlpha=alpha;
  const gradient=ctx.createRadialGradient(x,y,0,x,y,r);
  gradient.addColorStop(0,color); gradient.addColorStop(1,'transparent');
  ctx.fillStyle=gradient;
  ctx.fillRect(x-r,y-r,r*2,r*2);
  ctx.globalAlpha=1;
}
function edge(ctx,color,width=1,alpha=1) {
  ctx.globalAlpha=alpha;ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineCap='round';ctx.lineJoin='round';
}
function facet(ctx,points,color,alpha=1) {
  ctx.globalAlpha=alpha;ctx.fillStyle=color;ctx.beginPath();ctx.moveTo(...points[0]);
  for(const point of points.slice(1))ctx.lineTo(...point);
  ctx.closePath();ctx.fill();ctx.globalAlpha=1;
}
function sparkle(ctx,x,y,r,color,alpha) {
  facet(ctx,[[x-r,y],[x-r*.19,y-r*.2],[x,y-r],[x+r*.19,y-r*.2],[x+r,y],[x+r*.19,y+r*.2],[x,y+r],[x-r*.19,y+r*.2]],color,alpha);
}
function ambient(ctx,colors,time,color,count=24) {
  for(let n=0;n<count;n++){
    const x=28+seed(n+2)*335,y=19+seed(n+43)*140;
    const optical=.14+(.5+.5*Math.sin(time*1.3+n*.9))*.22;
    if(n%8===0) sparkle(ctx,x,y,2.6,colors[color],optical);
    else oval(ctx,x,y,n%6===0?1.7:.7,n%6===0?1.7:.7,colors[color],optical);
  }
}
function follow(body,x,y,dt,speed) {
  body.x=mix(body.x,x,ease(dt,speed));
  body.y=mix(body.y,y,ease(dt,speed*.85));
}

function setCaption(scene,name) {
  const caption=name??labels[scene.kind];
  if(scene.note.textContent===caption)return;
  scene.note.textContent=caption;
  scene.note.toggleAttribute('data-reveal',name!=null);
}

function orbitPoint(radius,angle) {
  const x=radius*Math.cos(angle),y=radius*.37*Math.sin(angle);
  return {
    x:solarCenter.x+x*Math.cos(solarTilt)-y*Math.sin(solarTilt),
    y:solarCenter.y+x*Math.sin(solarTilt)+y*Math.cos(solarTilt)
  };
}

function nearestSolarBody(scene) {
  let nearest=null,best=Infinity;
  for(const body of scene.solarBodies){
    const offset=distance(body,scene.mouse);
    if(offset<Math.max(body.size+4,10) && offset<best){nearest=body;best=offset;}
  }
  return nearest;
}

function paintSolarBody(ctx,body,c) {
  const {x,y,size:r,index}=body;
  function saturnRing(front){
    const start=front?0:Math.PI;
    edge(ctx,front?'#efcf9f':'#b9a585',front?2.1:1.65,front?.87:.57);
    ctx.beginPath();ctx.ellipse(x,y,r*1.82,r*.62,-.38,start,start+Math.PI);ctx.stroke();
    ctx.globalAlpha=1;
  }
  if(index===5)saturnRing(false);
  const gradient=ctx.createRadialGradient(x-r*.35,y-r*.45,.25,x+r*.05,y+r*.1,r*1.15);
  gradient.addColorStop(0,index===-1?'#fff4d0':c.light);
  gradient.addColorStop(index===-1?.48:.30,body.color);
  gradient.addColorStop(1,index===-1?'#c6733d':c.shadow);
  oval(ctx,x,y,r,r,gradient);
  if(index===2||index===4||index===5||index===-1){
    ctx.save();ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.clip();
    if(index===2){
      facet(ctx,[[x-4,y-3],[x-1,y-4],[x+2,y-1],[x+1,y+1],[x-1,y+3],[x-3,y+1]],c.green,.78);
    }else{
      for(const [offset,weight,opacity] of [[-.4,.12,.30],[.02,.21,.34],[.36,.13,.25]]){
        edge(ctx,offset>0?c.light:'#955448',r*weight,opacity);
        ctx.beginPath();ctx.moveTo(x-r,y+r*offset-.5);
        ctx.quadraticCurveTo(x,y+r*(offset+.18),x+r,y+r*offset-.6);ctx.stroke();
      }
    }
    ctx.restore();
  }
  if(index===5)saturnRing(true);
}

function planet(ctx,scene,c,dt,t) {
  ambient(ctx,c,t,'edge',20);
  scene.solarBodies=[sun,...planetCatalog.map((body,index)=>Object.assign(
    {index},body,orbitPoint(body.orbit,body.phase+t*body.speed)))];
  const hover=scene.mouse.active?nearestSolarBody(scene):null;
  const selection=hover??scene.solarBodies.find(body=>body.index===(scene.keyboardBody??scene.lockedBody));
  setCaption(scene,selection?.name);
  glow(ctx,sun.x,sun.y,'#f6bd79',63,.27);
  for(let i=0;i<planetCatalog.length;i++){
    const body=planetCatalog[i],active=selection?.index===i;
    edge(ctx,active?c.edge:c.blue,active?1.5:.72,active?.82:.30);
    ctx.beginPath();
    ctx.ellipse(sun.x,sun.y,body.orbit,body.orbit*.37,solarTilt,0,tau);
    ctx.stroke();
  }
  for(let i=0;i<31;i++){
    const dot=orbitPoint(78+seed(i+111)*6,seed(i+170)*tau+t*.09);
    const size=.37+seed(i+24)*.48;
    oval(ctx,dot.x,dot.y,size,size,c.edge,.18+seed(i+74)*.22);
  }
  for(const body of [...scene.solarBodies].sort((a,b)=>a.y-b.y)){
    if(selection?.index===body.index)glow(ctx,body.x,body.y,body.color,body.size+17,.49);
    paintSolarBody(ctx,body,c);
  }
  if(selection){
    edge(ctx,c.edge,1.2,.91);
    ctx.beginPath();ctx.arc(selection.x,selection.y,selection.size+(selection.index===5?10:5),0,tau);ctx.stroke();
    ctx.globalAlpha=1;
  }
  for(const pulse of scene.pulses){
    const age=scene.now-pulse.time;
    if(age>1.18)continue;
    const origin=Math.atan2((pulse.y-sun.y)*2.6,pulse.x-sun.x);
    const radius=clamp(distance(pulse,sun)*1.15,100,160);
    const angle=origin+(motion.matches?0:age*7.6*scene.response);
    const opacity=1-clamp(age/1.18,0,1);
    for(let i=motion.matches?4:11;i>=0;i--){
      const trail=orbitPoint(radius,angle-i*.056);
      const size=Math.max(.66,3.5-i*.27);
      oval(ctx,trail.x,trail.y,size,size,i>5?c.yellow:c.light,opacity*(1-i*.067));
      if(i===0)glow(ctx,trail.x,trail.y,c.yellow,13,opacity*.55);
    }
  }
}

function createWorld(kind) {
  const spec=worlds[kind];
  return spec?{spec,player:{x:195,y:116,vx:0,vy:0,direction:1},
    camera:{x:0,y:27},keys:new Set(),burst:null,zone:null,trail:[],lastTrail:0}:null;
}

function updateWorld(s,dt) {
  const w=s.world,p=w.player,cam=w.camera;
  let dx=0,dy=0;
  for(const key of w.keys){dx+=exploreKeys[key][0];dy+=exploreKeys[key][1];}
  if(dx||dy){
    const length=Math.hypot(dx,dy);dx/=length;dy/=length;
  }else if(s.mouse.down){
    const sx=s.mouse.x-(p.x-cam.x),sy=s.mouse.y-(p.y-cam.y);
    const length=Math.hypot(sx,sy);
    if(length>8){
      const strength=clamp((length-8)/55,0,1);
      dx=sx/length*strength;dy=sy/length*strength;
    }
  }
  const speed=w.spec.speed*(.55+.45*s.response);
  const lift=s.kind==='fish'&&w.burst&&s.now-w.burst.time<.65?1.25:1;
  const easeVelocity=motion.matches?1:ease(dt,dx||dy?9:7);
  p.vx=mix(p.vx,dx*speed*lift,easeVelocity);
  p.vy=mix(p.vy,dy*speed*.89*lift,easeVelocity);
  p.x=clamp(p.x+p.vx*dt,27,w.spec.width-27);
  p.y=clamp(p.y+p.vy*dt,31,w.spec.height-33);
  if(Math.abs(p.vx)>14)p.direction=p.vx<0?-1:1;
  const targetX=clamp(p.x-dimensions.width/2,0,w.spec.width-dimensions.width);
  const targetY=clamp(p.y-dimensions.height/2,0,w.spec.height-dimensions.height);
  if(motion.matches){cam.x=targetX;cam.y=targetY;}else follow(cam,targetX,targetY,dt,7);
  w.zone=w.spec.zones.find(zone=>distance(p,zone)<zone.reach)??null;
  setCaption(s,w.zone?.name);
}

function paintMiniMap(ctx,w,c,water) {
  const x=308,y=145,width=70,height=26;
  ctx.beginPath();ctx.roundRect(x,y,width,height,8);
  ctx.fillStyle=c.shadow;ctx.globalAlpha=.28;ctx.fill();
  edge(ctx,c.edge,.8,.26);ctx.stroke();ctx.globalAlpha=1;
  const point=(worldX,worldY)=>[x+6+worldX/w.spec.width*(width-12),y+4+worldY/w.spec.height*(height-8)];
  for(const zone of w.spec.zones){
    const [zx,zy]=point(zone.x,zone.y);
    oval(ctx,zx,zy,1.25,1.25,water?c.green:c.peach,.83);
  }
  const [px,py]=point(w.player.x,w.player.y);
  oval(ctx,px,py,2.35,2.35,c.light);
}

function paintWaterZone(ctx,z,c,t,active) {
  ctx.save();ctx.translate(z.x,z.y);
  const lift=active?1:.64;
  if(z.kind==='kelp'){
    glow(ctx,0,4,c.green,75,.14*lift);
    for(let i=0;i<12;i++){
      const x=-69+i*12, height=20+seed(91+i)*45;
      const wave=Math.sin(t*1.25+i*.55)*9;
      edge(ctx,i%3?c.green:c.cyan,1.6+seed(i+20)*2.5,(.26+seed(i+100)*.34)*lift);
      ctx.beginPath();ctx.moveTo(x,27);ctx.bezierCurveTo(x-wave,7,x+wave,-7,x+wave*.65,27-height);ctx.stroke();
      for(let n=1;n<=2;n++){
        const y=27-height*n*.32, side=(i+n)%2?1:-1;
        ctx.beginPath();ctx.moveTo(x+wave*.3,y);
        ctx.quadraticCurveTo(x+side*(8+n)+wave*.22,y-5,x+side*(11+n)+wave*.25,y-9);ctx.stroke();
      }
    }
  }else if(z.kind==='wreck'){
    ctx.rotate(-.13);glow(ctx,8,1,c.blue,70,.15*lift);
    facet(ctx,[[-71,0],[69,0],[42,24],[-49,24]],c.shadow,.86);
    facet(ctx,[[-34,-25],[18,-25],[38,0],[-42,0]],c.blue,.26);
    edge(ctx,c.edge,1.25,.54);ctx.beginPath();ctx.moveTo(-70,0);ctx.lineTo(68,0);ctx.lineTo(43,24);ctx.lineTo(-49,24);ctx.closePath();ctx.stroke();
    ctx.beginPath();ctx.moveTo(-20,-25);ctx.lineTo(-17,-49);ctx.moveTo(-17,-42);ctx.lineTo(20,-33);ctx.stroke();ctx.globalAlpha=1;
    for(let i=0;i<5;i++){
      const x=-42+i*19;
      if(active)glow(ctx,x,9,c.yellow,13,.43);
      oval(ctx,x,9,2.8,2.8,c.yellow,.26+.53*(active?1:0));
    }
  }else if(z.kind==='reef'){
    glow(ctx,0,-10,c.violet,78,.27*lift);
    for(let i=0;i<11;i++){
      const x=-62+i*12, tip=-12-seed(18+i)*43, lean=(seed(96+i)-.5)*38;
      const color=[c.peach,c.violet,c.cyan][i%3];
      edge(ctx,color,1.6+seed(i+2)*2,(.36+seed(i+19)*.36)*lift);
      ctx.beginPath();ctx.moveTo(x,24);ctx.quadraticCurveTo(x+5,4,x+lean,tip);
      ctx.moveTo(x+lean*.54,(tip+24)*.5);ctx.lineTo(x+lean*.62-9,tip+10);ctx.stroke();
      oval(ctx,x+lean,tip,2,2,color,.45*lift);
    }
  }else{
    glow(ctx,0,-12,c.peach,70,.27*lift);
    for(let i=0;i<5;i++){
      const x=-42+i*22,height=13+seed(i+80)*27;
      facet(ctx,[[x-15,24],[x-7,24-height],[x+6,22-height],[x+14,24]],c.shadow,.88);
      oval(ctx,x,23-height,6,2.7,c.peach,.57*lift);
    }
    for(let i=0;i<23;i++){
      const h=(seed(134+i)*76+t*(6+i%3))%76,x=-42+seed(i+79)*86+Math.sin(h*.13+i)*5;
      oval(ctx,x,-h,1+h*.014,1+h*.014,c.peach,(1-h/78)*.46*lift);
    }
  }
  ctx.restore();
}

function paintSkyZone(ctx,z,c,t,active) {
  ctx.save();ctx.translate(z.x,z.y);
  const lift=active?1:.67;
  glow(ctx,0,-5,z.kind==='mill'?c.yellow:c.violet,73,.18*lift);
  if(z.kind==='arch'){
    for(const [radius,opacity] of [[38,.55],[48,.29],[56,.16]]){
      edge(ctx,c.cyan,radius===38?2.3:1.2,opacity*lift);
      ctx.beginPath();ctx.ellipse(0,-12,radius,radius*.87,-.25,-Math.PI,0);ctx.stroke();
    }
    ctx.globalAlpha=1;
    for(const x of [-42,42])facet(ctx,[[x-12,9],[x+12,9],[x+7,26],[x-4,23]],c.violet,.63);
    for(let i=0;i<6;i++){
      const angle=i*tau/6+t*.75;
      sparkle(ctx,Math.cos(angle)*45,-11+Math.sin(angle)*36,2.4,c.yellow,.54*lift);
    }
  }else{
    facet(ctx,[[-77,12],[-47,-7],[39,-9],[75,9],[32,23],[-16,28]],c.light,.43*lift);
    facet(ctx,[[-77,12],[-16,28],[-2,51],[-49,36]],c.violet,.58);
    facet(ctx,[[-16,28],[32,23],[75,9],[55,28],[-2,51]],c.blue,.54);
    facet(ctx,[[-77,12],[-47,-7],[-8,10],[-16,28]],c.peach,.30);
    facet(ctx,[[-8,10],[39,-9],[75,9],[32,23],[-16,28]],c.light,.26);
    if(z.kind==='grove'){
      for(let i=0;i<6;i++){
        const x=-45+i*16,h=15+seed(111+i)*27;
        facet(ctx,[[x-8,11],[x,11-h],[x+9,11]],i%2?c.blue:c.green,.84);
        facet(ctx,[[x,11-h],[x+9,11],[x,11]],c.light,.48);
      }
    }else if(z.kind==='mill'){
      facet(ctx,[[-8,12],[-5,-35],[5,-35],[10,12]],c.peach,.96);
      facet(ctx,[[-10,-34],[0,-47],[10,-34]],c.light,.92);
      ctx.save();ctx.translate(0,-32);ctx.rotate(t*(active?1.45:.72));
      for(let i=0;i<4;i++){
        ctx.rotate(Math.PI/2);
        facet(ctx,[[2,-1],[28,-4],[25,5],[4,4]],c.light,.82);
        facet(ctx,[[3,0],[28,-4],[23,-1]],c.yellow,.75);
      }
      ctx.restore();
    }else{
      edge(ctx,c.yellow,3.0,.83);ctx.beginPath();ctx.arc(4,-13,19,.38,Math.PI*1.48);ctx.stroke();ctx.globalAlpha=1;
      sparkle(ctx,22,-26,5,c.light,.75*lift);
    }
  }
  ctx.restore();
}

function beginWorld(ctx,s,c,dt,t,water) {
  updateWorld(s,dt);
  const w=s.world;
  ctx.save();ctx.beginPath();ctx.rect(0,0,dimensions.width,dimensions.height);ctx.clip();
  glow(ctx,198,85,water?c.cyan:c.peach,211,water?.20:.15);
  ctx.translate(-w.camera.x,-w.camera.y);
  const baseX=Math.floor(w.camera.x/38)-3;
  for(let i=baseX;i<baseX+16;i++){
    const x=i*38+seed(30+i)*27;
    for(let j=0;j<5;j++){
      const y=seed(i*7+j+92)*w.spec.height;
      if(y<w.camera.y-15||y>w.camera.y+193)continue;
      if(water){
        const rise=(seed(i*14+j+5)*18+t*3)%18;
        oval(ctx,x,y-rise,.55+seed(i+j)*1.1,.55+seed(i+j)*1.1,c.cyan,.16+seed(i+j+3)*.3);
      }else{
        edge(ctx,j%2?c.light:c.blue,.8,.17+seed(i+j+3)*.18);
        ctx.beginPath();ctx.moveTo(x-13,y);ctx.quadraticCurveTo(x,y-5,x+14+seed(i+j)*22,y+1);ctx.stroke();ctx.globalAlpha=1;
      }
    }
  }
  for(const zone of w.spec.zones){
    if(zone.x<w.camera.x-105||zone.x>w.camera.x+dimensions.width+105)continue;
    if(zone.y<w.camera.y-90||zone.y>w.camera.y+dimensions.height+90)continue;
    (water?paintWaterZone:paintSkyZone)(ctx,zone,c,t,w.zone===zone);
  }
  const p=w.player;
  if(s.now-w.lastTrail>.075&&Math.hypot(p.vx,p.vy)>23&&!motion.matches){
    w.trail.push({x:p.x-p.direction*23,y:p.y+(water?9:1),time:s.now});
    w.lastTrail=s.now;
  }
  w.trail=w.trail.filter(point=>s.now-point.time<.75);
  for(const point of w.trail){
    const age=s.now-point.time,fade=1-age/.75;
    oval(ctx,point.x,point.y-(water?age*12:0),water?2+age:5+age*2,water?2+age:1,water?c.cyan:c.light,.49*fade);
  }
  if(w.burst){
    const elapsed=s.now-w.burst.time;
    if(elapsed<1){
      const radius=motion.matches?29:10+elapsed*57;
      edge(ctx,water?c.cyan:c.yellow,1.3,(1-elapsed)*.65);
      ctx.beginPath();ctx.ellipse(w.burst.x,w.burst.y,radius,radius*(water?.75:.43),0,0,tau);ctx.stroke();ctx.globalAlpha=1;
    }else w.burst=null;
  }
  return w;
}

function jelly(ctx,s,c,dt,t) {
  const world=beginWorld(ctx,s,c,dt,t,true),body=world.player;
  const motionStrength=clamp(Math.hypot(body.vx,body.vy)/world.spec.speed,0,1);
  const y=body.y+Math.sin(t*1.8)*3;
  glow(ctx,body.x,y+5,c.violet,52,.26);
  ctx.save();ctx.translate(body.x,y);
  ctx.rotate(clamp(body.vx/330,-.56,.56));
  ctx.scale(.66*(1+motionStrength*.21),.66*(1-motionStrength*.11));
  for(let i=0;i<8;i++){
    const n=i-3.5,start=n*7.8,wave=Math.sin(t*2.6+i*.69);
    const length=35+(3.5-Math.abs(n))*6+wave*4;
    const bend=wave*10-body.vx*.045;
    const gradient=ctx.createLinearGradient(0,12,0,length+14);
    gradient.addColorStop(0,i%2?c.violet:c.cyan);gradient.addColorStop(1,'transparent');
    edge(ctx,gradient,1.8+i%3*.55,.74);
    ctx.beginPath();ctx.moveTo(start,13);
    ctx.bezierCurveTo(start+bend*.8,31,start-bend*.5,length-8,start+bend,length+12);
    ctx.stroke();
  }
  ctx.globalAlpha=1;
  const membrane=ctx.createLinearGradient(-25,-39,26,37);
  membrane.addColorStop(0,c.light);membrane.addColorStop(.33,c.cyan);
  membrane.addColorStop(.74,c.violet);membrane.addColorStop(1,c.blue);
  ctx.fillStyle=membrane;ctx.globalAlpha=.8;
  ctx.beginPath();ctx.moveTo(-43,9);ctx.bezierCurveTo(-43,-35,34,-46,44,4);
  ctx.bezierCurveTo(47,17,25,24,0,22);ctx.bezierCurveTo(-28,24,-46,20,-43,9);ctx.fill();
  ctx.globalAlpha=1;
  edge(ctx,c.light,1.2,.54);ctx.beginPath();ctx.moveTo(-35,-5);
  ctx.quadraticCurveTo(-23,-28,9,-27);ctx.stroke();
  edge(ctx,c.cyan,1,.74);ctx.beginPath();ctx.moveTo(-40,11);
  ctx.bezierCurveTo(-23,24,28,24,42,9);ctx.stroke();
  const blink=Math.max(0,Math.cos(t*1.64))**24;
  const glance=clamp(body.vx*.022,-4,4);
  for(const side of [-1,1])oval(ctx,side*11+glance,2,2.4,Math.max(.58,4.4*(1-blink)),c.shadow,.87);
  ctx.restore();
  ctx.restore();
  paintMiniMap(ctx,world,c,true);
}

function fish(ctx,s,c,dt,t) {
  const world=beginWorld(ctx,s,c,dt,t,false),body=world.player;
  const angle=clamp(body.vy/(Math.abs(body.vx)+38)*.55,-.47,.47);
  const y=body.y+Math.sin(t*2.15)*2.4;
  glow(ctx,body.x,y,c.peach,59,.20);
  ctx.save();ctx.translate(body.x,y);ctx.rotate(body.direction*angle);ctx.scale(body.direction*.72,.72);
  const fin=Math.sin(t*5.7)*(world.burst?10:6);
  facet(ctx,[[-27,2],[-56,-21-fin*.9],[-48,0],[-60,16+fin*.6]],c.violet,.82);
  facet(ctx,[[-30,1],[-51,-3],[-57,17+fin*.58]],c.blue,.8);
  facet(ctx,[[-10,1],[-18,-34+fin*.37],[13,-11]],c.peach);
  facet(ctx,[[-18,-34+fin*.37],[13,-11],[-5,-5]],c.light,.75);
  facet(ctx,[[-31,0],[1,-17],[39,-3],[11,15],[-12,11]],c.peach);
  facet(ctx,[[1,-17],[39,-3],[-10,2]],c.light,.83);
  facet(ctx,[[-10,2],[39,-3],[11,15]],c.peach,.85);
  facet(ctx,[[-12,11],[-5,29+fin*.52],[17,11],[-1,4]],c.violet,.91);
  facet(ctx,[[-5,29+fin*.52],[17,11],[-1,4]],c.blue,.73);
  edge(ctx,c.shadow,1,.3);ctx.beginPath();ctx.moveTo(-31,0);ctx.lineTo(-10,2);
  ctx.lineTo(39,-3);ctx.stroke();
  oval(ctx,27,-4,2.6,2.5,c.shadow,.94);
  ctx.restore();
  ctx.restore();
  paintMiniMap(ctx,world,c,false);
}

function fireflies(ctx,s,c,dt,t) {
  const age=s.now-s.released;
  const gather=s.pattern?(s.mouse.down?1:clamp((2.7-age)/1.7,0,1)):0;
  const target=s.mouse.down?s.mouse:s.anchor;
  const cx=clamp(target.x,96,294),cy=clamp(target.y,63,115);
  const dots=s.points;
  const points=s.pattern?.points??[];
  const shown=gather>.14;
  setCaption(s,shown?s.pattern.name:null);
  for(let i=0;i<dots.length;i++){
    const dot=dots[i],shape=points.length?points[i%points.length]:[0,0];
    const x=dot.baseX+Math.sin(t*(.55+seed(i)*.57)+i)*15;
    const y=dot.baseY+Math.cos(t*.82+i*2.3)*9;
    const main=i<points.length;
    const targetX=cx+shape[0]+(main?0:(seed(i+2)-.5)*28);
    const targetY=cy+shape[1]+(main?0:(seed(i+9)-.5)*21);
    const weight=gather*(main?1:.57);
    follow(dot,mix(x,targetX,weight),mix(y,targetY,weight),motion.matches?.6:dt,6.8);
  }
  if(gather>.04){
    glow(ctx,cx,cy,c.green,93,.18*gather);
    edge(ctx,c.green,1.25,gather*.57);
    ctx.beginPath();
    for (const [i,j] of s.pattern.edges) {
      ctx.moveTo(dots[i].x,dots[i].y);ctx.lineTo(dots[j].x,dots[j].y);
    }
    ctx.stroke();
  }
  for(let i=0;i<dots.length;i++){
    const dot=dots[i];
    const proximity=s.mouse.active?clamp(1-distance(dot,s.mouse)/(52+48*s.response),0,1):0;
    const shine=.23+.27*(.5+.5*Math.sin(t*2.4+i*1.19))+proximity*.53+gather*.41;
    const color=i%3===0?c.yellow:c.green;
    if(shine>.41)glow(ctx,dot.x,dot.y,color,8+proximity*7,clamp(shine*.58,0,.76));
    if(i<(shown?points.length:7))sparkle(ctx,dot.x,dot.y,2.3+proximity*2+gather*1.6,color,clamp(shine,0,1));
    else oval(ctx,dot.x,dot.y,dot.r,dot.r,color,clamp(shine,0,1));
  }
  if(s.mouse.active)sparkle(ctx,s.mouse.x,s.mouse.y,4.8,c.light,.71);
}

const renderers={planet,jelly,fish,fireflies};

// Native host entry points. Screen coordinates are local to the 390 × 178 canvas.
function makeScene(kind) {
return {
  kind, mouse:Object.assign({active:false,down:false},middle), note:{textContent:labels[kind],toggleAttribute(){}},
  pulses:[], anchor:Object.assign({},middle), now:0, motionTime:0, released:-100, response:1,
  world:createWorld(kind), solarBodies:[], keyboardBody:null, lockedBody:null,
  pattern:null,patternsLeft:[],
  points:Array.from({length:31},(_,i)=>{
    const baseX=27+seed(i+10)*337,baseY=22+seed(i+51)*135;
    return {baseX,baseY,x:baseX,y:baseY,r:.75+seed(i+17)*1.6};
  })
};
}

function scenePulse(s,x,y) {
if(s.world){
  s.world.burst={x:s.world.player.x,y:s.world.player.y,time:s.now};
}else{
  s.pulses.push({x,y,time:s.now});
  if(s.pulses.length>8)s.pulses.shift();
}
}

function sceneRelease(s) {
if(!s.mouse.down)return;
s.mouse.down=false;
s.released=s.now;
s.anchor={x:s.mouse.x,y:s.mouse.y};
}

function sceneActivate(s) {
if(s.kind==='fireflies'){
  drawConstellation(s);
  s.released=s.now;
  s.anchor={x:s.mouse.x,y:s.mouse.y};
}else if(s.kind==='planet'){
  const index=s.keyboardBody;
  s.lockedBody=s.lockedBody===index?null:index;
  if(index===null)scenePulse(s,s.mouse.x,s.mouse.y);
}else scenePulse(s,s.mouse.x,s.mouse.y);
}

function scenePointer(s,event,x,y) {
if(event==='leave'){if(!s.mouse.down)s.mouse.active=false;return;}
s.mouse.x=x;
s.mouse.y=y;
s.mouse.active=true;
if(s.kind==='planet')s.keyboardBody=null;
if(event==='down'){
  s.mouse.down=true;
  if(s.kind==='fireflies'){
    drawConstellation(s);
  }else if(s.kind==='planet'){
    const index=nearestSolarBody(s)?.index??null;
    s.lockedBody=s.lockedBody===index?null:index;
    if(index===null)scenePulse(s,x,y);
  }else scenePulse(s,x,y);
}else if(event==='up')sceneRelease(s);
}

function sceneKey(s,key,pressed) {
if(key==='cancel'){
  if(s.world)s.world.keys.clear();
  sceneRelease(s);
  s.mouse.active=false;
  s.keyboardBody=null;
  return;
}
if(s.world && exploreKeys[key]){
  if(pressed)s.world.keys.add(key);
  else s.world.keys.delete(key);
  return;
}
if(!pressed)return;
if(key==='escape'){
  sceneKey(s,'cancel',true);
  s.lockedBody=null;
  return;
}
if(key==='activate'){sceneActivate(s);return;}
const arrow=exploreKeys[key];
if(!arrow)return;
if(s.kind==='planet'){
  const step=arrow[0]>0||arrow[1]<0?1:-1;
  const previous=s.keyboardBody??(step>0?-1:0);
  s.keyboardBody=(previous+step+planetCatalog.length)%planetCatalog.length;
  s.mouse.active=false;
}else if(s.kind==='fireflies'){
  s.mouse.active=true;
  s.mouse.x=clamp(s.mouse.x+arrow[0]*18,0,dimensions.width);
  s.mouse.y=clamp(s.mouse.y+arrow[1]*12,0,dimensions.height);
}
}

function sceneFrame(s,dt,colors,reduced) {
motion.matches=reduced;
s.now+=dt;
if(!reduced)s.motionTime+=dt;
s.pulses=s.pulses.filter(pulse=>s.now-pulse.time<1.7);
const canvas=new SceneCanvas();
renderers[s.kind](canvas,s,colors,dt,s.motionTime);
return {title:s.note.textContent,commands:canvas.commands};
}
