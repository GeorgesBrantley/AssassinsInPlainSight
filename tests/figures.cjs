// Run with node tests/figures.cjs. No DOM, game server or WebGL context needed.
const fs=require("node:fs"), vm=require("node:vm"), path=require("node:path");
const source=["engine.js","game.js"].map(file=>
  fs.readFileSync(path.join(__dirname,"..","dist",file),"utf8").split("try { boot(); }")[0]).join("\n");

const checks=String.raw`
function check(ok,message) { if (!ok) throw Error(message); }
const figures=ROSTER.map(prepareFigure);
const sum=[0,0], mesh=new Mesh(), finite=Number.isFinite;
const kinds=["bench-sit","bench-rise","bench-attack-kill","bench-attack-stun","bench-target-kill",
 "bench-target-stun","bench-stagger","bench-fall","stun-strike","stagger","eliminate","fall",
 "shoot","hay-enter","hay-exit","hay-shove","hay-search-kill","hay-search-stun","hay-ambush-kill","hay-ambush-stun"];
const actor={x:0,z:0,angle:.37,seed:1.3,phase:1.4,stride:0};
function render(f,props) {
  mesh.data.length=0;
  drawFigure(mesh,f,{...actor,...props},.7);
  check(mesh.data.length>0 && mesh.data.length%27===0,"missing triangles");
  let min=Infinity,max=-Infinity;
  for(let i=0;i<mesh.data.length;i++) {
    const v=mesh.data[i];
    if (!finite(v)) throw Error("invalid vertex "+JSON.stringify(props));
    if (i%9===1) { min=Math.min(min,v);max=Math.max(max,v); }
  }
  return {min,max};
}
for(const [index,full] of figures.entries()) {
  for(const [level,f] of [full,full.distant].entries()) {
    const standing=render(f,{});
    sum[level]+=mesh.data.length/27;
    check(standing.max>1.85 && standing.max<2.06,"standing height");
    const seated=render(f,{bench:"bench-1"});
    check(seated.min>=0 && seated.min<.03 && seated.max<1.8,"seated ground or height "+index);
    const cached=seatedParts(f);
    render(f,{stride:1.4,boosted:true});
    for(const activity of ["market","conversation"]) render(f,{activity});
    for(const kind of kinds) for(const age of [0,.4,1]) {
      const {min,max}=render(f,{animation:{kind,age,duration:1,x:.6,z:.1,angle:.2}});
      if(kind.endsWith("fall")) check(min>=0 && (age<1 || max<.94),"fall "+index);
      if(kind==="hay-enter" && age===1) check(max<0,"exposed above hay "+index);
    }
    check(cached===seatedParts(f),"held pose must reuse cached parts");
    mesh.data.length=0;
    drawFigure(mesh,f,{...actor,haybale:"hay-1"},1);
    check(!mesh.data.length,"hidden actor rendered");
  }
}
check(sum[1]<sum[0]*.8,"distant model reduction");

// Simulate a fully visible 10-player match plus all 150 citizens. Check
// stable part identities across frames, including an outfit copied by a crowd.
const batches=new Map(), frame=new Mesh();
let count=0;
frame.instances={append(part,...pose) {
  check(pose.slice(0,6).every(Number.isFinite),"invalid transform");
  batches.set(part,1+(batches.get(part)||0));count++;
}};
for(let n=0;n<3;n++) {
  count=0;
  for(let i=0;i<160;i++) {
    const full=figures[i%10];
    drawHighlighted(frame,i<40 ? full : full.distant,{...actor,x:i,phase:i+n,
      stride:i%5 ? 1 : 0,bench:i%5 ? null : "bench-1"},n,i===0?[1,0,0]:null);
  }
  check(count===960 && !frame.data.length,"unexpected CPU vertex expansion");
  check(batches.size<=120,"duplicate parts");
}
const totalTransforms=count;
for(let i=0;i<2;i++)drawFigure(frame,figures[0],{...actor,
  animation:{kind:"fall",x:0,z:0,angle:.5,duration:1,age:4}},i);
check(batches.get(figures[0].fallen)===2,"settled body must be cached");
"All "+figures.length+" outfits passed at both detail levels. "+sum.join(" / ")+" total triangles, "+totalTransforms+" part transforms for 160 actors.";
`;
console.log(vm.runInNewContext(source+"\n"+checks,{performance:{now:()=>0}}));
