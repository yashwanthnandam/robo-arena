/* The 3D arena. It reads only the replay M. 1 unit = 100 mm, z is up. calm: the viewer asked for less motion. */
function makeScene(host,M,calm){
const T=THREE,U=.01,PI=Math.PI,{min,max,cos,sin,exp,hypot,atan2}=Math;
const phone=matchMedia('(pointer:coarse)').matches;   // phones and tablets draw a little less
const g=new T.WebGLRenderer({antialias:true});g.setPixelRatio(min(phone?1.5:2,devicePixelRatio));g.toneMapping=T.ACESFilmicToneMapping;g.toneMappingExposure=1.1;
g.shadowMap.enabled=true;g.shadowMap.type=T.PCFSoftShadowMap;host.prepend(g.domElement);
const sc=new T.Scene(),cam=new T.PerspectiveCamera(38,1,.1,90);cam.up.set(0,0,1);sc.background=new T.Color('#1b0807');sc.fog=new T.Fog('#1b0807',24,62);
const random=n=>()=>{n=n+0x6D2B79F5|0;let t=Math.imul(n^n>>>15,1|n);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
const R=M.ring.diameter/2*U,H=M.ring.height*U,B=M.ring.border*U,Z=geo=>geo.rotateX(PI/2);

// Something bright for metal and paint to reflect
sc.environment=(()=>{const s=new T.Scene();s.background=new T.Color('#8c7468');
  for(const[x,y,z,w,h,c,k]of[[0,0,9,7,7,'#ffffff',7],[9,2,4,2,9,'#ffe0bd',6],[-9,-3,5,2,9,'#ffd0c0',5],[1,9,3,10,1.5,'#ffffff',3],[0,-9,3,10,1.5,'#ffb59a',3]]){
    const p=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({color:new T.Color(c).multiplyScalar(k),side:T.DoubleSide}));p.position.set(x,y,z);p.lookAt(0,0,0);s.add(p)}
  const p=new T.PMREMGenerator(g),t=p.fromScene(s,.02).texture;p.dispose();return t})();
sc.add(new T.HemisphereLight(0xffe6d8,0x6a1c12,1.1));
const spot=(x,y,z,c,k,a)=>{const l=new T.SpotLight(c,k,0,a,.55);l.position.set(x,y,z);sc.add(l,l.target);return l};
const key=spot(-4,-5,13,0xfff1e0,820,.46);key.castShadow=true;key.shadow.mapSize.setScalar(phone?1024:2048);key.shadow.normalBias=.02;key.shadow.camera.near=6;key.shadow.camera.far=22;
spot(7,7,10,0xffb39a,260,.5);

const mat=(c,o={})=>new T.MeshStandardMaterial({color:c,roughness:.6,...o}),lam=(c,o={})=>new T.MeshLambertMaterial({color:c,...o});
const steel=()=>mat('#e3e7ea',{metalness:.85,roughness:.3}),black=mat('#1c1918',{roughness:.5});
const add=(p,geo,m,x=0,y=0,z=0,cast=true)=>{const o=new T.Mesh(geo,m);o.position.set(x,y,z);o.castShadow=cast;o.receiveShadow=true;p.add(o);return o};
const paint2d=(w,h,f)=>{const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d'),t=new T.CanvasTexture(c);t.colorSpace=T.SRGBColorSpace;t.anisotropy=8;f(x);t.redo=()=>{f(x);t.needsUpdate=true};return t};
const FONT='"Dela Gothic One","Arial Black",sans-serif';

// Ring and stage
{const r=random(5);
 const top=paint2d(1024,1024,x=>{x.fillStyle='#141010';x.fillRect(0,0,1024,1024);x.lineWidth=1;for(let i=0;i<420;i++){x.strokeStyle=`rgba(255,240,225,${.015+r()*.05})`;const a=r()*7,d=r()*500,q=r()*.5;x.beginPath();x.arc(512,512,d,a,a+q);x.stroke()}
   x.fillStyle='#b9a394';for(const s of[-1,1])x.fillRect(512+s*64-7,512-78,14,156)});
 add(sc,Z(new T.CylinderGeometry(R,R+.04,H,128)),mat('#f1e9df',{roughness:.5,envMapIntensity:.35}),0,0,H/2);
 add(sc,new T.CircleGeometry(R-B,128),mat('#fff',{map:top,roughness:.5,envMapIntensity:.3}),0,0,H+.003,false);
 const mat2=paint2d(1024,1024,x=>{x.fillStyle='#8f2013';x.fillRect(0,0,1024,1024);x.strokeStyle='#75180e';x.lineWidth=3;for(let i=0;i<=1024;i+=64){x.beginPath();x.moveTo(i,0);x.lineTo(i,1024);x.moveTo(0,i);x.lineTo(1024,i);x.stroke()}
   x.strokeStyle='#efe1d2';x.lineWidth=9;x.beginPath();x.arc(512,512,352,0,7);x.stroke()});
 add(sc,new T.CircleGeometry(8.4,96),mat('#fff',{map:mat2,roughness:.95,envMapIntensity:.12}),0,0,0,false)}

if(M.ring.rim){const h=M.ring.rim*U,stripes=paint2d(1024,64,x=>{x.fillStyle='#f3ead9';x.fillRect(0,0,1024,64);x.fillStyle='#16110f';for(let i=0;i<16;i++){x.beginPath();x.moveTo(i*64,64);x.lineTo(i*64+32,64);x.lineTo(i*64+64,0);x.lineTo(i*64+32,0);x.fill()}});stripes.wrapS=T.RepeatWrapping;stripes.repeat.x=5;
 const wrap=mat('#fff',{map:stripes,roughness:.5,envMapIntensity:.3,side:T.DoubleSide});
 for(const r of[R,R-.12])add(sc,Z(new T.CylinderGeometry(r,r,h,128,1,true)),wrap,0,0,H+h/2);
 add(sc,new T.RingGeometry(R-.12,R,128),mat('#ffc23d',{roughness:.4}),0,0,H+h)}

// LED ribbon: the score runs round the stage
let words=['',''];const led=paint2d(2048,96,x=>{x.fillStyle='#120606';x.fillRect(0,0,2048,96);x.font=`58px ${FONT}`;x.textBaseline='middle';x.textAlign='center';x.fillStyle='#fff3e4';x.fillText(words[0],512,52,960);x.fillStyle='#ffb938';x.fillText(words[1],1536,52,960)});
led.wrapS=T.RepeatWrapping;led.repeat.x=-3;
add(sc,Z(new T.CylinderGeometry(8.4,8.4,.72,96,1,true)),new T.MeshBasicMaterial({map:led,side:T.BackSide}),0,0,.36,false);
add(sc,Z(new T.CylinderGeometry(8.62,8.62,.78,96,1,true)),lam('#5a1a11'),0,0,.39,false);
add(sc,new T.RingGeometry(8.38,8.64,96),lam('#d9c3ae'),0,0,.78,false);

// Stands
const ROWS=8,row=k=>({r:9.5+k*1.08,z:.35+k*.62});
{const p=[new T.Vector2(8.95,0)];for(let k=0;k<ROWS;k++){const{r,z}=row(k);p.push(new T.Vector2(r-.54,z),new T.Vector2(r+.54,z))}p.push(new T.Vector2(19,row(ROWS-1).z+.2),new T.Vector2(19,12));
 add(sc,Z(new T.LatheGeometry(p,96)),lam('#651c12',{flatShading:true,side:T.DoubleSide}),0,0,0,false)}
// Lamps
{const n=14,ring=new T.InstancedMesh(new T.SphereGeometry(.3,12,8),new T.MeshBasicMaterial({color:'#fff2dc',fog:false}),n),m=new T.Matrix4();
 for(let i=0;i<n;i++)ring.setMatrixAt(i,m.makeTranslation(17.6*cos(i/n*2*PI),17.6*sin(i/n*2*PI),8.6));ring.frustumCulled=false;sc.add(ring);
 const glow=new T.CanvasTexture((()=>{const c=document.createElement('canvas');c.width=c.height=64;const x=c.getContext('2d'),q=x.createRadialGradient(32,32,0,32,32,32);q.addColorStop(0,'rgba(255,255,255,1)');q.addColorStop(.25,'rgba(255,225,180,.5)');q.addColorStop(1,'rgba(255,190,130,0)');x.fillStyle=q;x.fillRect(0,0,64,64);return c})());
 for(let i=0;i<n;i++){const s=new T.Sprite(new T.SpriteMaterial({map:glow,blending:T.AdditiveBlending,depthWrite:false,fog:false,opacity:.55}));s.position.set(17.3*cos(i/n*2*PI),17.3*sin(i/n*2*PI),8.6);s.scale.setScalar(4.2);sc.add(s)}
 sc.userData.glow=glow}

// Crowd: people and robots. Each side wears the colour of its robot.
const fans=[];{const r=random(11);
 for(let k=0;k<ROWS;k++){const{r:d,z}=row(k),n=Math.floor(2*PI*d/.78);for(let i=0;i<n;i++){const a=(i+(k%2)/2)/n*2*PI;if(r()<.07||Math.abs(sin(a*4))<.6/d)continue;fans.push({x:(d+.05)*cos(a),y:(d+.05)*sin(a),z,a,side:cos(a)>0?1:0,bot:r()<.22,s:.88+r()*.24,p:r()*7,hop:.5+r()*.5,q:r(),u:r()})}}}
const shirts=['#e9dccb','#c23b26','#e0a02b','#33627d','#3a2b28','#7b2d26','#bd8350','#4f7d6c'],skins=['#f0c8a4','#c98d5e','#8a5a3a','#593a29','#dfab83'],hair=['#241a17','#4a2f22','#8c5a2b','#1b1b20'];
const people=fans.filter(f=>!f.bot),bots2=fans.filter(f=>f.bot);
const herd=(list,geo,m,h,colour)=>{const x=new T.InstancedMesh(geo,m,list.length),o=new T.Object3D(),c=new T.Color();list.forEach((f,i)=>{o.position.set(f.x,f.y,f.z+h*f.s);o.rotation.set(0,0,f.a+PI);o.scale.setScalar(f.s);o.updateMatrix();x.setMatrixAt(i,o.matrix);if(colour)x.setColorAt(i,c.set(colour(f)))});x.frustumCulled=false;sc.add(x);return{x,list,h}};
const shirt=f=>f.q<.42?M.robots[f.side].color:shirts[Math.floor(f.u*shirts.length)];
const herds=[herd(people,Z(new T.CapsuleGeometry(.23,.34,3,8)),lam('#fff'),.4,shirt),herd(people,new T.SphereGeometry(.19,10,8),lam('#fff'),.98,f=>skins[Math.floor(f.u*97%skins.length)]),
 herd(people,new T.SphereGeometry(.2,10,5,0,2*PI,0,1.35).rotateX(PI/2).translate(-.03,0,.03),lam('#fff'),.98,f=>hair[Math.floor(f.u*53%hair.length)]),
 herd(bots2,new T.BoxGeometry(.34,.44,.62),lam('#fff'),.4,f=>f.q<.5?M.robots[f.side].color:'#8c8f93'),herd(bots2,new T.BoxGeometry(.32,.4,.3),lam('#c9cdd0'),.92),
 herd(bots2,new T.BoxGeometry(.04,.28,.09).translate(.16,0,0),new T.MeshBasicMaterial({color:'#8ff0ff'}),.94)];
let hop=0;function crowd(now,e){if(e===hop&&!e)return;hop=e;for(const{x,list,h}of herds){const a=x.instanceMatrix.array;list.forEach((f,i)=>{a[i*16+14]=f.z+h*f.s+e*f.hop*Math.abs(sin(now*.0052*(.8+f.hop*.5)+f.p))*.42});x.instanceMatrix.needsUpdate=true}}

// Robots. What you see is what was built: parts under a glass lid, and one eye for each distance sensor.
const slab=(l,w,h,r,b,hole)=>{const s=new T.Shape(),box=(p,x,y,q)=>{p.moveTo(-x+q,-y);p.lineTo(x-q,-y);p.absarc(x-q,-y+q,q,-PI/2,0);p.lineTo(x,y-q);p.absarc(x-q,y-q,q,0,PI/2);p.lineTo(-x+q,y);p.absarc(-x+q,y-q,q,PI/2,PI);p.lineTo(-x,-y+q);p.absarc(-x+q,-y+q,q,PI,PI*1.5)};
  box(s,l/2-b,w/2-b,max(.005,r-b));if(hole){const p=new T.Path();box(p,l/2-hole,w/2-hole,max(.01,r-hole/2));s.holes.push(p)}
  return new T.ExtrudeGeometry(s,{depth:h-2*b,bevelThickness:b,bevelSize:b,bevelSegments:3,curveSegments:8}).translate(0,0,-h/2+b)};
const screw=(p,x,y,z,r=.035,tilt)=>{const q=new T.Group();add(q,Z(new T.CylinderGeometry(r,r*1.1,.02,14)),steel(),0,0,.01);add(q,new T.BoxGeometry(r*1.5,r*.35,.006),black,0,0,.02).rotation.z=x*9+y*5;q.position.set(x,y,z);if(tilt)q.rotation.y=tilt;p.add(q)};
const TYRE={rubber:['#262322',.75],silicone:['#3a4650',.5],plastic:['#d9d2c5',.35]};
const bots=[],tags=[];M.robots.forEach(r=>{const body=new T.Group(),ws={},eyes=[],arm=new T.Group(),lidOf=new T.Group();sc.add(body);body.add(arm);if(r.weapon)arm.position.set(...r.weapon.hinge.map(v=>v*U));const col=new T.Color(r.color),deep=mat(col.clone().multiplyScalar(.5),{roughness:.5});
  const paint=new T.MeshPhysicalMaterial({color:r.color,roughness:.38,clearcoat:.9,clearcoatRoughness:.18}),by=k=>r.shapes.find(s=>s.kind===k);
  for(const s of r.shapes){const[a,b,c]=s.size.map(v=>v*U),q=new T.Group();q.position.set(...s.pos.map(v=>v*U));q.rotation.y=s.pitch*PI/180;if(s.on==='weapon'){q.position.sub(arm.position);arm.add(q)}else body.add(q);
    if(s.kind==='chassis'){
      add(q,slab(a,b,c,.09,.018,.055),paint);add(q,new T.BoxGeometry(a-.08,b-.08,.03),deep,0,0,-c/2+.03);
      lidOf.position.set(0,0,q.position.z+c/2-.02);body.add(lidOf);add(lidOf,new T.BoxGeometry(a-.1,b-.1,.012),new T.MeshPhysicalMaterial({color:'#d8f1ff',transparent:true,opacity:.16,roughness:.04,depthWrite:false}),0,0,-.015,false);
      for(const x of[-1,1])for(const y of[-1,1]){add(q,Z(new T.CylinderGeometry(.065,.065,c-.02,16)),paint,x*(a/2-.085),y*(b/2-.085),0);screw(q,x*(a/2-.085),y*(b/2-.085),c/2-.008)}
      const lum=col.r*.3+col.g*.59+col.b*.11,tag=paint2d(512,150,x=>{x.fillStyle=r.color;x.fillRect(0,0,512,150);x.fillStyle=lum>.35?'#1a1210':'#fff';x.font=`92px ${FONT}`;x.textAlign='center';x.textBaseline='middle';x.fillText(r.name,256,80,480)});
      const w=b-.3,l=min(.24,a*.28),n=add(lidOf,new T.BoxGeometry(w,l,.014),[paint,paint,paint,paint,mat('#fff',{map:tag,roughness:.4}),paint],-a/2+l/2+.06,0,0);n.rotation.z=-PI/2;tags.push(tag);
      for(const y of[-1,1])add(q,new T.BoxGeometry(.02,.12,.05),new T.MeshBasicMaterial({color:'#ff3b22'}),-a/2-.002,y*(b/2-.16),c*.18,false);
      for(let i=0;i<3;i++)add(q,new T.BoxGeometry(.012,b*.34,.022),black,-a/2,0,c*(.2-i*.17),false);
    }else if(s.kind==='electronics'){add(q,new T.BoxGeometry(a,b,.016),mat('#1f7a4c',{roughness:.5}),0,0,-.05);add(q,new T.BoxGeometry(.1,.1,.02),black,-.04,0,-.035);add(q,new T.BoxGeometry(.05,.08,.02),black,.08,.03,-.035);
      for(const y of[-.07,.07])add(q,new T.BoxGeometry(.2,.012,.014),mat('#e5bd5b',{metalness:1,roughness:.3}),0,y,-.036);add(q,new T.SphereGeometry(.012,8,6),new T.MeshBasicMaterial({color:'#7dffb0'}),.11,-.04,-.034,false);
    }else if(s.kind==='battery'){add(q,slab(a,b,c,.03,.012),mat('#23252b',{roughness:.45}));add(q,new T.BoxGeometry(a*.36,b+.004,c+.004),mat('#f08a24',{roughness:.5}),a*.2);
    }else if(s.kind==='ballast')add(q,slab(a,b,c,.02,.012),steel());
    else if(s.kind==='motor')add(q,new T.CylinderGeometry(c/2,c/2,b,20),steel());
    else if(s.kind==='skid')add(q,new T.SphereGeometry(a,14,10),steel());
    else if(s.kind==='wheel'){const[c1,c2]=TYRE[r.wheels]||TYRE.rubber,t=a,h=b/2,e=.018,tyre=mat(c1,{roughness:c2});
      add(q,new T.LatheGeometry([[t*.72,-h],[t-e,-h],[t,-h+e],[t,h-e],[t-e,h],[t*.72,h]].map(v=>new T.Vector2(...v)),40),Object.assign(tyre,{side:T.DoubleSide}));
      add(q,new T.CylinderGeometry(t*.73,t*.73,b*.82,32),mat('#eceff1',{metalness:.6,roughness:.35}));
      const out=s.on==='left'?1:-1;for(let i=0;i<5;i++){const n=i/5*2*PI;add(q,new T.CylinderGeometry(t*.15,t*.15,.012,14),black,t*.44*cos(n),out*(h*.82+.002),t*.44*sin(n),false)}
      add(q,new T.CylinderGeometry(t*.17,t*.2,.03,12),deep,0,out*(h*.82+.01),0);
      for(let i=0;i<20;i++){const n=i/20*2*PI,x=add(q,new T.BoxGeometry(.012,b*.9,.022),tyre,t*cos(n),0,t*sin(n),false);x.rotation.y=-n}
      ws[s.on]=q;
    }else if(s.kind==='flipper'){add(q,new T.BoxGeometry(a,b,c),steel());for(const y of[-1,0,1])add(q,new T.BoxGeometry(a*.8,.05,.05),paint,-a*.06,y*(b/2-.09),c/2+.02);
      add(q,new T.CylinderGeometry(.05,.05,b*.9,14),black,-a/2,0,0);for(let i=0;i<5;i++)add(q,new T.BoxGeometry(.07,b*.1,.004),mat(i%2?'#16110f':'#ffc23d'),a/2-.04,(i-2)*b*.2,c/2+.002,false);
    }else if(s.kind==='blade'){add(q,new T.BoxGeometry(a,b,c*.8),steel());for(const x of[-1,1]){add(q,new T.BoxGeometry(a*.2,b*1.06,c*1.25),mat('#ff5a2b',{roughness:.35,metalness:.3}),x*a*.41,0,0)}
    }else if(s.kind==='disc'){add(q,new T.CylinderGeometry(a,a,b,28),mat('#2a2624',{roughness:.4,metalness:.5}));for(const y of[-1,1])add(q,new T.CylinderGeometry(a*.35,a*.35,.02,16),steel(),0,y*b/2,0);
    }else if(s.kind==='arm')add(q,new T.BoxGeometry(a,b,c),paint);
    else if(s.kind==='shaft'){add(q,new T.BoxGeometry(a,b,c),mat('#3a3431',{roughness:.45}));add(q,new T.CylinderGeometry(.075,.075,.3,18),steel(),a/2,0,0);for(const y of[-1,1])add(body,new T.BoxGeometry(.13,.05,.16),paint,arm.position.x,y*.17,arm.position.z-.04);
    }else if(s.kind==='head'){add(q,slab(a,b,c,.03,.015),steel());for(const z of[-1,1])add(q,new T.BoxGeometry(a*1.08,b*1.04,.03),mat('#ffc23d',{roughness:.4}),0,0,z*c*.3);
    }else if(s.kind==='wedge'||s.kind==='skirt'){add(q,new T.BoxGeometry(a,b,c),steel());const w=s.kind==='wedge';
      for(const y of[-1,0,1])if(w)screw(q,-a/2+.06,y*(b/2-.1),c/2,.028);else{const n=new T.Group();n.position.set(a/2,y*(b/2-.1),c/2-.05);n.rotation.y=PI/2;screw(n,0,0,0,.024);q.add(n)}
    }}
  const ch=by('chassis'),top=(ch.pos[2]+ch.size[2]/2)*U,list=r.eyes||[[40,22,0],[40,-22,0]];
  let er=.115;list.forEach((p,i)=>list.forEach((q,j)=>{if(i<j){const d=hypot(p[0]-q[0],p[1]-q[1])*U/2;if(d>.02)er=min(er,d*.95)}}));
  for(const[x,y,yaw]of list){const e=new T.Group(),lim=(v,n)=>max(-n,min(n,v));e.position.set(lim(x*U,ch.size[0]*U/2-er*.75),lim(y*U,ch.size[1]*U/2-er*.75),top+er*.5);body.add(e);
    add(e,Z(new T.CylinderGeometry(er*1.06,er*1.14,er*.6,20)),paint,0,0,-er*.45);
    const ball=new T.Group();e.add(ball);add(ball,new T.SphereGeometry(er,24,16),new T.MeshPhysicalMaterial({color:'#fffdf8',roughness:.15,clearcoat:1}));
    const pu=add(ball,new T.SphereGeometry(er*.55,16,12),mat('#120c0a',{roughness:.1}),er*.56,0,.0);pu.scale.x=.9;add(ball,new T.SphereGeometry(er*.14,8,6),new T.MeshBasicMaterial({color:'#fff'}),er*1.02,-er*.16,er*.24,false);
    const lid=add(e,new T.SphereGeometry(er*1.1,20,8,0,2*PI,0,1.08).rotateX(PI/2),paint);lid.rotation.set(0,.28,yaw*PI/180);lid.rotateX(Math.sign(y||0)*-.42);eyes.push({ball,yaw:yaw*PI/180})}
  // when a part breaks off, its looks move to a loose group that follows the replay
  const home=[[ws.left,body],[ws.right,body],[arm,body],[lidOf,body]].map(([g,p])=>({g,p,at:g.position.clone(),loose:new T.Group()}));home.forEach(h=>sc.add(h.loose));
  bots.push({body,ws,eyes,arm,home,paint,fresh:paint.color.clone(),kind:r.weapon?.kind})});
const smoke=Array.from({length:26},()=>{const s=new T.Sprite(new T.SpriteMaterial({map:sc.userData.glow,color:'#8a7f78',transparent:true,depthWrite:false,fog:false}));s.visible=false;sc.add(s);return s});
/* Damage seen at time t: loose parts, scorched paint, smoke. hp: health of both robots, 0 to 100. */
function wear(s,hp){const gone=[{},{}];for(const[at,i,p]of s.breaks)if(at<=s.t)gone[i][p]=1;
  bots.forEach((b,i)=>b.home.forEach((h,j)=>{const p=['left','right','weapon','lid'][j],f=gone[i][p]&&s.a[3]?.find(x=>x[0]===i&&x[1]===j),to=f?h.loose:h.p;if(h.g.parent!==to){to.add(h.g);if(f){h.g.position.set(0,0,0);if(j>1)h.g.rotation.set(0,0,0)}else{h.g.position.copy(h.at);h.g.rotation.set(0,0,0)}}
    if(f){const n=s.n[3]?.find(x=>x[0]===i&&x[1]===j)||f;h.loose.position.set(...[2,3,4].map(q=>(f[q]+(n[q]-f[q])*s.k)*10));h.loose.quaternion.copy(qa.set(f[6],f[7],f[8],f[5]).slerp(qb.set(n[6],n[7],n[8],n[5]),s.k))}}));
  let u=0;bots.forEach((b,i)=>{const x=hp[i];b.paint.color.copy(b.fresh).lerp(soot,x<70?min(.62,(70-x)/100):0);const n=x>45?0:x>0?5:13;
    for(let j=0;j<n&&u<smoke.length;j++){const life=1100,q=((s.t+j*life/n)%life)/life,r=random(i*99+j+Math.floor((s.t+j*life/n)/life)*13),m=smoke[u++];m.visible=true;m.position.set(b.body.position.x+(r()-.5)*.6,b.body.position.y+(r()-.5)*.6,b.body.position.z+.35+q*1.5);m.scale.setScalar(.35+q*(x>0?.9:1.5));m.material.opacity=(x>0?.28:.5)*sin(q*PI);m.material.color.set(x<=0&&q<.35?'#ff8a3a':'#8a7f78')}});
  for(;u<smoke.length;u++)smoke[u].visible=false}
const soot=new T.Color('#1a1412');

const qa=new T.Quaternion(),qb=new T.Quaternion();
// Sparks, flash and confetti are worked out from the time alone, so pause, slow motion and scrubbing all look right
const NS=90,sparks=new T.InstancedMesh(new T.BoxGeometry(1,.017,.017),new T.MeshBasicMaterial({color:'#ffc46b',blending:T.AdditiveBlending,depthWrite:false,fog:false}),NS);sparks.frustumCulled=false;sc.add(sparks);
const flash=new T.Sprite(new T.SpriteMaterial({map:sc.userData.glow,blending:T.AdditiveBlending,depthWrite:false,depthTest:false,fog:false}));flash.visible=false;sc.add(flash);
const NC=170,paper=new T.InstancedMesh(new T.PlaneGeometry(.16,.1),new T.MeshBasicMaterial({side:T.DoubleSide}),NC);paper.frustumCulled=false;paper.visible=false;sc.add(paper);
const o=new T.Object3D(),X=new T.Vector3(1,0,0),v=new T.Vector3(),none=new T.Matrix4().makeScale(0,0,0);
function burst(hits,t,rub){let n=0;flash.visible=false;
  const puff=(h,k,life,power)=>{const r=random(h[0]*7+k);for(let i=0;i<k&&n<NS;i++){const a=r()*2*PI,s=(1.5+r()*5.5)*power,up=(1+r()*4.5)*power,l=life*(.45+r()*.55),q=(t-h[0])/1000;if(q>l/1000)continue;
      v.set(cos(a)*s,sin(a)*s,up-9.8*q);const z=h[3]*10+up*q-4.9*q*q;if(z<.02)continue;o.position.set(h[1]*10+cos(a)*s*q,h[2]*10+sin(a)*s*q,z);const len=v.length();o.quaternion.setFromUnitVectors(X,v.normalize());const f=1-q*1000/l;o.scale.set(.03+len*.035*f,f,f);o.updateMatrix();sparks.setMatrixAt(n++,o.matrix)}};
  for(const h of hits){const q=t-h[0];if(q<0||q>650)continue;const p=min(1.25,h[4]);puff(h,Math.round(18+42*p),600,.55+p*.6);if(q<110){flash.visible=true;flash.position.set(h[1]*10,h[2]*10,h[3]*10+.1);flash.scale.setScalar((.7+1.5*p)*(1-q/150))}}
  if(rub)for(let i=0;i<3;i++){const h0=Math.floor(t/90-i)*90;puff([h0,rub[0]/10,rub[1]/10,rub[2]/10],5,240,.42)}
  for(let i=n;i<NS;i++)sparks.setMatrixAt(i,none);sparks.instanceMatrix.needsUpdate=true}
const boom=Array.from({length:9},()=>{const s=new T.Sprite(new T.SpriteMaterial({map:sc.userData.glow,blending:T.AdditiveBlending,depthWrite:false,fog:false}));s.visible=false;sc.add(s);return s});
function blast(at,q){const r=random(41);boom.forEach((b,i)=>{const x=r()-.5,y=r()-.5,z=r(),late=i*22,w=(q-late)/520;b.visible=w>=0&&w<1;if(!b.visible)return;b.position.set(at.x+x*(.5+w*1.6),at.y+y*(.5+w*1.6),at.z+.2+z*(.4+w*1.8));b.scale.setScalar((i?1.1:2.6)*(.5+w*1.5));b.material.opacity=(1-w)*.9;b.material.color.set(w<.25?'#fff0c0':w<.6?'#ff9a3d':'#b5301a')})}
function party(win,s){paper.visible=win>=0&&s>=0&&s<4.2&&!calm;if(!paper.visible)return;const r=random(99),c=new T.Color();
  for(let i=0;i<NC;i++){const x=(r()-.5)*11,y=(r()-.5)*11,z=3+r()*8-(1.5+r()*1.3)*s,w=r()*7;o.position.set(x+sin(s*2+w)*.4,y+cos(s*1.7+w)*.4,z);o.rotation.set(s*(2+r()*5)+w,s*(1+r()*4),w);o.scale.setScalar(z<.05?0:1);o.updateMatrix();paper.setMatrixAt(i,o.matrix);if(!party.done)paper.setColorAt(i,c.set(i%3?M.robots[win].color:i%2?'#fff':'#ffd23e'))}
  if(!party.done){party.done=true;paper.instanceColor.needsUpdate=true}paper.instanceMatrix.needsUpdate=true}

// Camera: follows the fight a little. Drag to turn, scroll or pinch to zoom.
let az=-1.12,el=.43,di=12.4,f=null;const ptr=new Map();let gap=0;const el0=g.domElement,goal=new T.Vector3();
el0.addEventListener('pointerdown',e=>{ptr.set(e.pointerId,[e.clientX,e.clientY]);el0.setPointerCapture(e.pointerId);gap=0});
el0.addEventListener('pointermove',e=>{const p=ptr.get(e.pointerId);if(!p)return;const x=e.clientX-p[0],y=e.clientY-p[1];ptr.set(e.pointerId,[e.clientX,e.clientY]);
  if(ptr.size===1){az-=x*.007;el=max(.3,min(1.5,el+y*.005))}else{const[a,b]=[...ptr.values()],d=hypot(a[0]-b[0],a[1]-b[1]);if(gap)zoom(gap/d);gap=d}api.dirty=true});
for(const n of['pointerup','pointercancel'])el0.addEventListener(n,e=>{ptr.delete(e.pointerId);gap=0});
const zoom=k=>{di=max(5,min(22,di*k));api.dirty=true};el0.addEventListener('wheel',e=>{e.preventDefault();zoom(exp(e.deltaY*.001))},{passive:false});
const P=[new T.Vector3(),new T.Vector3()];
const api={dirty:true,
  size(){const w=host.clientWidth,h=host.clientHeight;if(!w||!h)return;g.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix();api.dirty=true},
  words(a,b){if(a!==words[0]||b!==words[1]){words=[a,b];led.redo();api.dirty=true}},
  fonts(){led.redo();tags.forEach(t=>t.redo());api.dirty=true},
  cut(){f=null;party.done=false},
  /* a,n: frames around time t, k: how far between them, hits, win: winner or -1, party: seconds since the round ended or -1, dt: real seconds since the last draw. Returns true while the camera still moves. */
  draw(s){const{a,n,k,t,hits}=s;
    bots.forEach((b,i)=>{const p=a[i+1],q=n[i+1],mix=j=>p[j]+(q[j]-p[j])*k;P[i].set(mix(0)*10,mix(1)*10,mix(2)*10);b.body.position.copy(P[i]);b.body.quaternion.copy(qa.set(p[4],p[5],p[6],p[3]).slerp(qb.set(q[4],q[5],q[6],q[3]),k));
      if(s.party>=0&&i===s.win&&!calm)b.body.position.z+=Math.abs(sin(s.party*7))*.28*exp(-s.party*.9);
      if(!b.home[0].g.parent||b.home[0].g.parent===b.body)b.ws.left.rotation.y=mix(7);if(b.home[1].g.parent===b.body)b.ws.right.rotation.y=mix(8);
      if(b.kind&&b.arm.parent===b.body)b.arm.rotation.y=(b.kind==='hammer'?1:-1)*mix(10)});
    if(s.hp){wear(s,s.hp);blast(P[s.ko?1-s.win:0],s.ko&&s.win>=0?t-s.ko:-1)}
    bots.forEach((b,i)=>{v.copy(P[1-i]);b.body.worldToLocal(v.copy(P[1-i]));const d=atan2(v.y,v.x);for(const e of b.eyes){let x=d-e.yaw;x-=Math.round(x/(2*PI))*2*PI;e.ball.rotation.z=e.yaw+max(-.6,min(.6,x))}});
    const gap2=P[0].distanceTo(P[1]),on=P[0].z>H-.05&&P[1].z>H-.05;
    burst(s.ko&&s.win>=0&&t>=s.ko?[...hits,[s.ko,P[1-s.win].x/10,P[1-s.win].y/10,P[1-s.win].z/10,1.5]]:hits,t,gap2<1.12&&on&&hits.length&&t>hits[0][0]+300&&s.party<0?[(P[0].x+P[1].x)/2,(P[0].y+P[1].y)/2,H+.06]:null);
    party(s.win,s.party);crowd(s.now,calm?0:s.party>=0&&s.win>=0?max(0,1-s.party/4.2):hits.some(h=>t>=h[0]&&t<h[0]+700&&h[4]>.5)?.45:0);
    goal.addVectors(P[0],P[1]).multiplyScalar(.5);const hug=M.ring.rim?max(.6,min(1.1,.46+gap2*.13)):max(.72,min(1,.62+gap2*.12));goal.set(goal.x*(M.ring.rim?.8:.55),goal.y*(M.ring.rim?.8:.55),.55);
    if(calm){goal.set(0,0,.4)}const want=calm?1:hug;if(!f)f={p:goal.clone(),z:want};else{const m=1-exp(-min(.1,s.dt)*2.6);f.p.lerp(goal,m);f.z+=(want-f.z)*m}
    const fit=di*f.z*max(1,1.05/cam.aspect),c=cos(el)*fit;cam.position.set(f.p.x+cos(az)*c,f.p.y+sin(az)*c,f.p.z*.5+sin(el)*fit);
    let jolt=0;if(!calm)for(const h of hits){const q=t-h[0];if(q>=0&&q<400)jolt+=.16*min(1.3,h[4])*exp(-q/95)*sin(q*.11)}
    cam.position.z+=jolt;cam.lookAt(f.p.x,f.p.y+jolt*.4,f.p.z);
    led.offset.x=calm?0:s.now*.00002%1;g.render(sc,cam);return f.p.distanceTo(goal)>.01||Math.abs(f.z-want)>.004}};
const watch=new ResizeObserver(()=>api.size());watch.observe(host);api.size();api.close=()=>{watch.disconnect();g.dispose();g.forceContextLoss();g.domElement.remove()};return api}
