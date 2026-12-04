/* 3D trail map: terrain from USGS elevation draped with satellite or shaded-relief imagery,
   runs as ribbons, lifts as cables with towers, parking lots and lodges from OpenStreetMap.
   Loaded into the page by snow.py (inlined). Uses three.js (jsdelivr) loaded on first open. */
(function(){
var THREE=null,loading=null;
function loadThree(){if(THREE)return Promise.resolve(THREE);if(!loading)loading=import("https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.min.js").then(function(m){THREE=m;return m});return loading}
function esc(t){return String(t==null?"":t).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})}
var H=function(){return window.TMH||{}};
var FT=3.28084;
function ft(m){return Math.round(m*FT).toLocaleString()+"'"}
function mi(m){var x=m/1609.34;return x<0.25?Math.round(m*FT).toLocaleString()+" ft":x.toFixed(x<10?2:1)+" mi"}
var PI={parking:["P","#2563eb","Parking"],lodge:["⌂","#7c3aed","Lodge"],food:["🍴","#c2410c","Food"],lodging:["🛏","#0f766e","Lodging"],bus:["🚌","#0369a1","Bus stop"],shop:["⛷","#475569","Shop / rentals"],tickets:["🎟","#475569","Tickets"],patrol:["✚","#dc2626","Ski patrol"],building:["▪","#64748b","Building"]};

window.open3D=function(rid,G,e,title){
  if(!G||!G.dem){alert("3D map not available for this resort yet.");return}
  var ov=document.createElement("div");ov.className="m3d";
  ov.innerHTML='<div class="m3bar"><b class="m3t">'+esc(title||rid)+' · 3D</b>'
   +'<span class="tmseg" data-k="base"><button class="on" data-v="sat">Satellite</button><button data-v="hill">Terrain</button></span>'
   +'<span class="tmseg" data-k="col"><button class="on" data-v="diff">Trail colors</button><button data-v="stat">Open / closed</button></span>'
   +'<span class="tmseg" data-k="lab"><button class="on" data-v="all">All labels</button><button data-v="key">Lifts + parking</button><button data-v="none">None</button></span>'
   +'<span class="tmseg" data-k="view"><button data-v="base">Base view</button><button data-v="top">Top down</button></span>'
   +'<button class="m3x">✕ Close</button></div>'
   +'<div class="m3c"><div class="m3msg">Loading 3D map…</div><div class="m3labs"></div><div class="m3info" hidden></div></div>'
   +'<div class="m3leg"></div>';
  document.body.appendChild(ov);document.body.style.overflow="hidden";
  var box=ov.querySelector(".m3c"),labsDiv=ov.querySelector(".m3labs"),info=ov.querySelector(".m3info"),msg=ov.querySelector(".m3msg"),leg=ov.querySelector(".m3leg");
  var st={base:"sat",col:"diff",lab:"all"},alive=true,R=null;
  function close(){alive=false;if(R&&R.dispose)R.dispose();ov.remove();document.body.style.overflow="";document.removeEventListener("keydown",onKey)}
  function onKey(ev){if(ev.key==="Escape")close()}
  document.addEventListener("keydown",onKey);
  ov.querySelector(".m3x").addEventListener("click",close);
  function legend(){var h=H(),DC=h.DC||{},COL=h.COL||{};
    leg.innerHTML=(st.col==="diff"?'<span><b style="background:'+DC.g+'"></b>Beginner</span><span><b style="background:'+DC.b+'"></b>Intermediate</span><span><b style="background:#111"></b>Advanced / expert</span><span><b style="background:'+DC.p+'"></b>Park</span><span>Faded = closed</span><span><b style="background:'+(h.LIFTC||"#e11d48")+';height:4px;outline:2px solid #111"></b>Open lift</span><span><b style="background:'+(h.LIFTX||"#f6a5b4")+';outline:2px solid #111"></b>Closed lift</span>'
      :'<span><b style="background:'+COL.o+'"></b>Open</span><span><b style="background:'+COL.h+'"></b>On hold</span><span><b style="background:'+COL.c+'"></b>Closed</span><span>Lifts = raised cables with towers and black labels</span>')
      +'<span><b style="background:#2563eb;opacity:.5"></b>Parking</span><span class="m3hint">Drag to turn · pinch or scroll to zoom · two fingers or right-drag to move · tap anything for details</span><span class="m3src">Elevation USGS 3DEP · map data © OpenStreetMap · imagery USGS</span>'}
  legend();
  Promise.all([loadThree(),decode(G.dem.file)]).then(function(r){if(!alive)return;msg.remove();R=build(r[0],r[1])}).catch(function(err){msg.textContent="3D map could not load ("+(err&&err.message||err)+"). Your browser may not support WebGL."});

  function decode(src){return new Promise(function(ok,bad){var im=new Image();im.onload=function(){var c=document.createElement("canvas");c.width=im.width;c.height=im.height;var x=c.getContext("2d");x.drawImage(im,0,0);
    var d=x.getImageData(0,0,im.width,im.height).data,n=im.width*im.height,a=new Float32Array(n);for(var i=0;i<n;i++){a[i]=((d[4*i]<<16)+(d[4*i+1]<<8)+d[4*i+2])/10-500}ok({w:im.width,h:im.height,z:a})};im.onerror=function(){bad(new Error("elevation file"))};im.src=src})}

  function build(T,D){
    var b=G.dem.bounds,S=b[0][0],W=b[0][1],N=b[1][0],E=b[1][1],lat0=(S+N)/2,lon0=(W+E)/2,kx=111320*Math.cos(lat0*Math.PI/180),ky=110540;
    var Wm=(E-W)*kx,Hm=(N-S)*ky,zmin=Infinity,zmax=-Infinity;for(var i=0;i<D.z.length;i++){if(D.z[i]<zmin)zmin=D.z[i];if(D.z[i]>zmax)zmax=D.z[i]}
    function hAt(lon,lat){var x=(lon-W)/(E-W)*(D.w-1),y=(N-lat)/(N-S)*(D.h-1);x=Math.min(Math.max(x,0),D.w-1);y=Math.min(Math.max(y,0),D.h-1);
      var x0=Math.floor(x),y0=Math.floor(y),x1=Math.min(x0+1,D.w-1),y1=Math.min(y0+1,D.h-1),fx=x-x0,fy=y-y0,z=D.z;
      return z[y0*D.w+x0]*(1-fx)*(1-fy)+z[y0*D.w+x1]*fx*(1-fy)+z[y1*D.w+x0]*(1-fx)*fy+z[y1*D.w+x1]*fx*fy}
    function P(lon,lat,up){return new T.Vector3((lon-lon0)*kx,hAt(lon,lat)-zmin+(up||0),-(lat-lat0)*ky)}
    var renderer=new T.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));
    box.insertBefore(renderer.domElement,labsDiv);
    var scene=new T.Scene();scene.background=new T.Color(0xcfe0f0);
    var span=Math.max(Wm,Hm),cam=new T.PerspectiveCamera(42,1,10,span*8);
    scene.add(new T.HemisphereLight(0xffffff,0x6b7d8f,1.15));var sun=new T.DirectionalLight(0xffffff,1.25);sun.position.set(-0.6*span,0.9*span,0.5*span);scene.add(sun);
    // terrain
    var geo=new T.PlaneGeometry(Wm,Hm,D.w-1,D.h-1);geo.rotateX(-Math.PI/2);var pos=geo.attributes.position;
    for(var j=0;j<pos.count;j++)pos.setY(j,D.z[j]-zmin);geo.computeVertexNormals();
    var tl=new T.TextureLoader(),tex={};function texOf(k){if(!tex[k]){var f=k==="sat"?G.img.file:(G.hill||G.img).file;tex[k]=tl.load(f,function(){draw()});tex[k].colorSpace=T.SRGBColorSpace;tex[k].anisotropy=4}return tex[k]}
    var tmat=new T.MeshLambertMaterial({map:texOf(st.base)}),terrain=new T.Mesh(geo,tmat);scene.add(terrain);
    // skirt so the edges read as a block
    var groups={runs:new T.Group(),lifts:new T.Group(),park:new T.Group()};scene.add(groups.runs,groups.lifts,groups.park);
    var h=H(),DC=h.DC,COL=h.COL,dcat=h.dcat,codesR=(e&&e.map&&e.map.runs)||"",codesL=(e&&e.map&&e.map.lifts)||"";
    var groomed={};((e&&e.runs)||[]).forEach(function(r){groomed[(r.n||"").toLowerCase()]=r.g});
    function dens(seg,step){var out=[];for(var i=1;i<seg.length;i++){var a=seg[i-1],c=seg[i],dx=(c[0]-a[0])*kx,dy=(c[1]-a[1])*ky,d=Math.hypot(dx,dy),n=Math.max(1,Math.ceil(d/step));
        for(var k=0;k<n;k++){var t=k/n;out.push([a[0]+t*(c[0]-a[0]),a[1]+t*(c[1]-a[1])])}}out.push(seg[seg.length-1]);return out}
    function ribbon(seg,width,up){var pts=dens(seg,12).map(function(p){return P(p[0],p[1],up)}),n=pts.length;if(n<2)return null;var v=new Float32Array(n*6),idx=[];
      for(var i=0;i<n;i++){var a=pts[Math.max(0,i-1)],c=pts[Math.min(n-1,i+1)],dx=c.x-a.x,dz=c.z-a.z,l=Math.hypot(dx,dz)||1,nx=-dz/l*width/2,nz=dx/l*width/2;
        v.set([pts[i].x+nx,pts[i].y,pts[i].z+nz,pts[i].x-nx,pts[i].y,pts[i].z-nz],i*6);if(i){var q=2*i;idx.push(q-2,q-1,q,q-1,q+1,q)}}
      var g=new T.BufferGeometry();g.setAttribute("position",new T.BufferAttribute(v,3));g.setIndex(idx);return{g:g,pts:pts}}
    var feats=[];// for picking + labels
    function segLen(pts){var l=0;for(var i=1;i<pts.length;i++)l+=pts[i].distanceTo(pts[i-1]);return l}
    function mid(pts){var L=segLen(pts),acc=0;for(var i=1;i<pts.length;i++){var d=pts[i].distanceTo(pts[i-1]);if(acc+d>=L/2){return pts[i-1].clone().lerp(pts[i],(L/2-acc)/(d||1))}acc+=d}return pts[0].clone()}
    // runs
    var runObjs=[];
    function drawRuns(){groups.runs.clear();runObjs.forEach(function(o){o.g.dispose()});runObjs=[];var byName={};
      G.runs.forEach(function(f,i){var c=codesR.charAt(i)||"u",open=c==="o"||c==="h",cat=dcat(f.d),col=st.col==="diff"?DC[cat]:(c==="u"?"#aab4bf":COL[c]);
        var mat=new T.MeshBasicMaterial({color:col,transparent:true,opacity:open?0.95:(st.col==="diff"?0.45:0.8),depthWrite:false,polygonOffset:true,polygonOffsetFactor:-4,polygonOffsetUnits:-4,side:T.DoubleSide});
        f.g.forEach(function(seg){var r=ribbon(seg,open?13:9,2.5);if(!r)return;var m=new T.Mesh(r.g,mat);groups.runs.add(m);runObjs.push(r);
          var key=f.n||("run"+i);var o=byName[key]||(byName[key]={kind:"run",f:f,c:c,cat:cat,open:open,pts:[],len:0,best:null,bl:-1});var l=segLen(r.pts);o.pts.push(r.pts);o.len+=l;if(l>o.bl){o.bl=l;o.best=r.pts}})});
      feats=feats.filter(function(x){return x.kind!=="run"});Object.keys(byName).forEach(function(k){var o=byName[k];o.at=mid(o.best);o.at.y+=4;
        var hs=[];o.pts.forEach(function(p){p.forEach(function(q){hs.push(q.y)})});o.drop=Math.max.apply(null,hs)-Math.min.apply(null,hs);feats.push(o)})}
    // lifts
    function liftCol(c,open){return st.col==="diff"?(open?(H().LIFTC||"#e11d48"):(H().LIFTX||"#f6a5b4")):(c==="u"?"#aab4bf":COL[c])}
    function drawLifts(){groups.lifts.clear();feats=feats.filter(function(x){return x.kind!=="lift"});
      G.lifts.forEach(function(f,i){var c=codesL.charAt(i)||"u",open=c==="o"||c==="h",col=liftCol(c,open),pts=[];f.g.forEach(function(s){s.forEach(function(p){pts.push(p)})});if(pts.length<2)return;
        var a=P(pts[0][0],pts[0][1]),z=P(pts[pts.length-1][0],pts[pts.length-1][1]);if(a.y>z.y){var t=a;a=z;z=t}
        var len=a.distanceTo(z),n=Math.max(2,Math.round(len/30)),cable=[];
        for(var k=0;k<=n;k++){var p=a.clone().lerp(z,k/n);p.y+=12;cable.push(p)}
        // keep the cable above the ground
        cable.forEach(function(p){var lon=p.x/kx+lon0,lat=-p.z/ky+lat0,gy=hAt(lon,lat)-zmin;if(p.y<gy+7)p.y=gy+7});
        var path=new T.CatmullRomCurve3(cable,false,"catmullrom",0.05),tube=new T.TubeGeometry(path,Math.max(8,n*2),open?6:5,6,false);
        var mat=new T.MeshLambertMaterial({color:col,emissive:new T.Color(col).multiplyScalar(0.35)});groups.lifts.add(new T.Mesh(tube,mat));
        var tmat=new T.MeshLambertMaterial({color:0x4b5563});var step=Math.max(1,Math.round(140/(len/n)));
        for(var k=step;k<n;k+=step){var p=cable[k],lon=p.x/kx+lon0,lat=-p.z/ky+lat0,gy=hAt(lon,lat)-zmin,hgt=Math.max(6,p.y-gy);var tw=new T.Mesh(new T.CylinderGeometry(1.4,1.8,hgt,6),tmat);tw.position.set(p.x,gy+hgt/2,p.z);groups.lifts.add(tw)}
        [a,z].forEach(function(s){var bx=new T.Mesh(new T.BoxGeometry(22,14,22),new T.MeshLambertMaterial({color:open?0x1f2937:0x6b7280}));bx.position.set(s.x,s.y+7,s.z);groups.lifts.add(bx)});
        var at=a.clone().lerp(z,0.5);at.y+=16;feats.push({kind:"lift",f:f,i:i,c:c,open:open,pts:[cable],at:at,top:z.y+zmin,bot:a.y+zmin,len:len})})}
    // parking lots and places
    function drawPois(){groups.park.clear();feats=feats.filter(function(x){return x.kind!=="poi"});
      (G.pois||[]).forEach(function(p){var at=P(p.c[0],p.c[1],6);
        if(p.k==="parking"&&p.poly&&p.poly.length>3){var ring=p.poly.slice(0,-1),pts2=ring.map(function(q){return new T.Vector2((q[0]-lon0)*kx,-(q[1]-lat0)*ky)}),tris=T.ShapeUtils.triangulateShape(pts2,[]),v=[];
          function hv(q){return [q.x,hAt(q.x/kx+lon0,-q.y/ky+lat0)-zmin+2.5,q.y]}
          function sub(a,b2,c,d){var ab=a.distanceTo(b2),bc=b2.distanceTo(c),ca=c.distanceTo(a);if(d>6||Math.max(ab,bc,ca)<14){v.push.apply(v,hv(a).concat(hv(b2),hv(c)));return}
            if(ab>=bc&&ab>=ca){var m=a.clone().lerp(b2,0.5);sub(a,m,c,d+1);sub(m,b2,c,d+1)}else if(bc>=ca){var m2=b2.clone().lerp(c,0.5);sub(a,b2,m2,d+1);sub(a,m2,c,d+1)}else{var m3=c.clone().lerp(a,0.5);sub(a,b2,m3,d+1);sub(m3,b2,c,d+1)}}
          tris.forEach(function(t){sub(pts2[t[0]],pts2[t[1]],pts2[t[2]],0)});
          var g=new T.BufferGeometry();g.setAttribute("position",new T.Float32BufferAttribute(v,3));
          groups.park.add(new T.Mesh(g,new T.MeshBasicMaterial({color:0x2563eb,transparent:true,opacity:0.42,depthWrite:false,side:T.DoubleSide,polygonOffset:true,polygonOffsetFactor:-6,polygonOffsetUnits:-6})));
          var ol=new T.BufferGeometry().setFromPoints(p.poly.map(function(q){return P(q[0],q[1],3)}));groups.park.add(new T.Line(ol,new T.LineBasicMaterial({color:0x1d4ed8})))}
        feats.push({kind:"poi",p:p,at:at,pts:[[at]]})})}
    drawRuns();drawLifts();drawPois();
    // ---- camera + controls (orbit around a target) ----
    var tgt=new T.Vector3(0,(zmax-zmin)*0.35,0),sph={r:span*1.15,th:0,ph:0.95};
    var ex={x0:1e9,x1:-1e9,z0:1e9,z1:-1e9};feats.forEach(function(f){if(f.kind==="poi")return;f.pts.forEach(function(sg){sg.forEach(function(q){ex.x0=Math.min(ex.x0,q.x);ex.x1=Math.max(ex.x1,q.x);ex.z0=Math.min(ex.z0,q.z);ex.z1=Math.max(ex.z1,q.z)})})});
    if(ex.x0>ex.x1)ex={x0:-Wm/2,x1:Wm/2,z0:-Hm/2,z1:Hm/2};var cx=(ex.x0+ex.x1)/2,cz=(ex.z0+ex.z1)/2,ext=Math.max(ex.x1-ex.x0,ex.z1-ex.z0,800);
    function gy(x,z){return hAt(x/kx+lon0,-z/ky+lat0)-zmin}
    function baseView(){var lifts=feats.filter(function(x){return x.kind==="lift"});var bx=0,bz=0,tx=0,tz=0;
      if(lifts.length){lifts.forEach(function(l){var a=l.pts[0][0],z=l.pts[0][l.pts[0].length-1];bx+=a.x;bz+=a.z;tx+=z.x;tz+=z.z});bx/=lifts.length;bz/=lifts.length;tx/=lifts.length;tz/=lifts.length}
      var dx=bx-tx,dz=bz-tz;if(Math.hypot(dx,dz)<1){dx=0;dz=1}sph.th=Math.atan2(dx,dz);sph.ph=0.98;var asp=Math.max(0.6,Math.min(1.6,box.clientWidth/box.clientHeight));sph.r=ext*(asp<1?1.4:0.95);var mx=lifts.length?cx+(bx-cx)*0.35:cx,mz=lifts.length?cz+(bz-cz)*0.35:cz;tgt.set(mx,gy(mx,mz),mz)}
    function topView(){sph.ph=0.06;sph.th=0;var asp=Math.max(0.6,Math.min(1.6,box.clientWidth/box.clientHeight));sph.r=ext*(asp<1?1.9:1.25);tgt.set(cx,gy(cx,cz),cz)}
    baseView();
    function placeCam(){var sp=Math.sin(sph.ph);cam.position.set(tgt.x+sph.r*sp*Math.sin(sph.th),tgt.y+sph.r*Math.cos(sph.ph),tgt.z+sph.r*sp*Math.cos(sph.th));cam.lookAt(tgt)}
    var need=true;function draw(){need=true}
    function size(){var w=box.clientWidth,hh=box.clientHeight;renderer.setSize(w,hh,false);renderer.domElement.style.width=w+"px";renderer.domElement.style.height=hh+"px";cam.aspect=w/hh;cam.updateProjectionMatrix();draw()}
    window.addEventListener("resize",size);size();
    // labels
    var labEls=[];
    function seatsOf(f){return window.liftSpec?window.liftSpec(f,e):null}
    function labels(){var w=box.clientWidth,hh=box.clientHeight,placed=[],out=[],v=new T.Vector3(),cand=[];
      if(st.lab!=="none")feats.forEach(function(x,fi){var pri,txt,cls;
        if(x.kind==="lift"){var sp=seatsOf(x.f);txt='🚡 '+(x.open?'<i class="m3dot"></i>':'')+esc(x.f.n||"Lift")+(sp&&sp.short?' <small>'+esc(sp.short)+'</small>':'');cls="m3l lift"+(x.open?" op":" cl");pri=5e6}
        else if(x.kind==="poi"){var k=PI[x.p.k]||PI.building;if(st.lab==="key"&&x.p.k!=="parking"&&x.p.k!=="lodge")return;if(x.p.k==="building"&&st.lab!=="all")return;
          txt='<span class="m3ic" style="background:'+k[1]+'">'+k[0]+'</span>'+(x.p.n?esc(x.p.n):(x.p.k==="parking"?"":esc(k[2])));cls="m3l poi";pri=(x.p.k==="parking"?3e6+(x.p.area||0):x.p.k==="lodge"?3.5e6:2e6)}
        else{if(st.lab!=="all")return;if(!x.f.n)return;var DS=H().DS||{};txt=(DS[x.cat]?DS[x.cat]+" ":"")+esc(x.f.n);cls="m3l run"+(x.open?"":" c")+" d"+x.cat;pri=1e6+Math.min(9e5,x.len)+(x.open?5e5:0)}
        v.copy(x.at).project(cam);if(v.z>1||v.z<-1)return;var sx=(v.x+1)/2*w,sy=(1-v.y)/2*hh;if(sx<-40||sy<-20||sx>w+40||sy>hh+20)return;
        var dist=cam.position.distanceTo(x.at);if(x.kind==="run"&&dist>span*1.6)return;if(x.kind==="poi"&&x.p.k!=="parking"&&x.p.k!=="lodge"&&dist>span*1.1)return;
        cand.push({x:sx,y:sy,txt:txt,cls:cls,fi:fi,pri:pri-dist*20,len:(x.f&&x.f.n||x.p&&x.p.n||"P").length})});
      cand.sort(function(a,b){return b.pri-a.pri});
      var html="";for(var i=0;i<cand.length&&placed.length<90;i++){var c=cand[i],bw=c.len*6.6+(c.cls.indexOf("poi")>=0?26:c.cls.indexOf("lift")>=0?60:14),bh=17,r={x0:c.x-bw/2,x1:c.x+bw/2,y0:c.y-bh/2,y1:c.y+bh/2},hit=false;
        for(var j=0;j<placed.length;j++){var q=placed[j];if(r.x0<q.x1&&r.x1>q.x0&&r.y0<q.y1&&r.y1>q.y0){hit=true;break}}if(hit)continue;placed.push(r);
        html+='<span data-fi="'+c.fi+'" class="'+c.cls+'" style="left:'+Math.round(c.x)+'px;top:'+Math.round(c.y)+'px">'+c.txt+'</span>'}
      labsDiv.innerHTML=html}
    function loop(){if(!alive)return;requestAnimationFrame(loop);if(!need)return;need=false;placeCam();renderer.render(scene,cam);labels()}
    loop();
    labsDiv.addEventListener("click",function(ev){var t=ev.target.closest("[data-fi]");if(!t)return;var f=feats[+t.getAttribute("data-fi")];if(!f)return;info.innerHTML=describe(f)+'<button class="m3ix">✕</button>';info.hidden=false;info.querySelector(".m3ix").onclick=function(){info.hidden=true}});
    // pointer controls
    var el=renderer.domElement,ptrs={},last=null,moved=0,downAt=null;el.style.touchAction="none";
    function two(){var k=Object.keys(ptrs);return k.length>=2?[ptrs[k[0]],ptrs[k[1]]]:null}
    function pan(dx,dy){var s=sph.r/box.clientHeight*1.1,fx=Math.cos(sph.th),fz=-Math.sin(sph.th);tgt.x-=dx*s*fx;tgt.z-=dx*s*fz;var gx=Math.sin(sph.th),gz=Math.cos(sph.th);tgt.x-=dy*s*gx;tgt.z-=dy*s*gz;
      tgt.x=Math.max(-Wm/2,Math.min(Wm/2,tgt.x));tgt.z=Math.max(-Hm/2,Math.min(Hm/2,tgt.z));var lon=tgt.x/kx+lon0,lat=-tgt.z/ky+lat0;tgt.y=hAt(lon,lat)-zmin}
    function zoom(f){sph.r=Math.max(250,Math.min(span*3,sph.r*f))}
    el.addEventListener("pointerdown",function(ev){el.setPointerCapture(ev.pointerId);ptrs[ev.pointerId]={x:ev.clientX,y:ev.clientY,b:ev.button,sh:ev.shiftKey};moved=0;downAt={x:ev.clientX,y:ev.clientY,t:Date.now()}})
    el.addEventListener("pointermove",function(ev){var p=ptrs[ev.pointerId];if(!p)return;var dx=ev.clientX-p.x,dy=ev.clientY-p.y;moved+=Math.abs(dx)+Math.abs(dy);
      var tw=two();if(tw){var o=tw.map(function(q){return{x:q.x,y:q.y}});p.x=ev.clientX;p.y=ev.clientY;var n=two(),d0=Math.hypot(o[0].x-o[1].x,o[0].y-o[1].y),d1=Math.hypot(n[0].x-n[1].x,n[0].y-n[1].y);
        if(d0>0&&d1>0)zoom(d0/d1);pan(((n[0].x+n[1].x)-(o[0].x+o[1].x))/2,((n[0].y+n[1].y)-(o[0].y+o[1].y))/2);draw();return}
      p.x=ev.clientX;p.y=ev.clientY;
      if(p.b===2||p.sh)pan(dx,dy);else{sph.th-=dx*0.006;sph.ph=Math.max(0.05,Math.min(1.42,sph.ph-dy*0.005))}draw()});
    function up(ev){delete ptrs[ev.pointerId];if(downAt&&moved<8&&Date.now()-downAt.t<500&&!Object.keys(ptrs).length)pick(ev.clientX,ev.clientY);downAt=null}
    el.addEventListener("pointerup",up);el.addEventListener("pointercancel",function(ev){delete ptrs[ev.pointerId]});
    el.addEventListener("contextmenu",function(ev){ev.preventDefault()});
    el.addEventListener("wheel",function(ev){ev.preventDefault();zoom(Math.exp(ev.deltaY*0.0012));draw()},{passive:false});
    // tap to identify (screen-space nearest feature)
    function pick(cx,cy){var rc=el.getBoundingClientRect(),x=cx-rc.left,y=cy-rc.top,w=rc.width,hh=rc.height,v=new T.Vector3(),best=null,bd=18;
      function scr(p){v.copy(p).project(cam);return{x:(v.x+1)/2*w,y:(1-v.y)/2*hh,ok:v.z<1}}
      feats.forEach(function(f){var lim=f.kind==="poi"?22:f.kind==="lift"?16:12;f.pts.forEach(function(seg){var prev=null;for(var i=0;i<seg.length;i+=(seg.length>60?2:1)){var s=scr(seg[i]);if(!s.ok){prev=null;continue}
        var d;if(prev){var ax=prev.x,ay=prev.y,bx=s.x-ax,by=s.y-ay,L=bx*bx+by*by||1,t=Math.max(0,Math.min(1,((x-ax)*bx+(y-ay)*by)/L));d=Math.hypot(x-ax-t*bx,y-ay-t*by)}else d=Math.hypot(x-s.x,y-s.y);
        var adj=d-(f.kind==="poi"?6:f.kind==="lift"?3:0);if(d<lim&&adj<bd){bd=adj;best=f}prev=s}})});
      if(!best){info.hidden=true;return}info.innerHTML=describe(best)+'<button class="m3ix">✕</button>';info.hidden=false;info.querySelector(".m3ix").onclick=function(){info.hidden=true}}
    function describe(x){var h=H(),W=h.WORD||{},C=h.COL||{};
      if(x.kind==="lift"){var sp=seatsOf(x.f)||{},vert=x.top-x.bot,o='<b>'+esc(x.f.n||"Lift")+'</b> <span class="m3st" style="color:'+(x.c==="u"?"#667":C[x.c])+'">'+esc(W[x.c]||"")+'</span><br>';
        o+=esc(sp.label||"Lift")+'<br>Bottom '+ft(x.bot)+' → top '+ft(x.top)+' · '+ft(vert).replace("'","")+' ft vertical<br>Length about '+mi(x.len)+(sp.cap?' · about '+Number(sp.cap).toLocaleString()+' riders/hr':'')+(sp.dur?' · ride about '+esc(sp.dur)+' min':'');return o}
      if(x.kind==="run"){var g=groomed[(x.f.n||"").toLowerCase()],DN=h.DN||{},DS=h.DS||{};return '<b>'+(DS[x.cat]?DS[x.cat]+" ":"")+esc(x.f.n||"Unnamed run")+'</b> <span class="m3st" style="color:'+(x.c==="u"?"#667":C[x.c])+'">'+esc(W[x.c]||"")+'</span><br>'+esc(DN[x.cat]||"Run")+(g===true?' · groomed today':g===false?' · not groomed':'')+'<br>About '+mi(x.len)+' long · '+Math.round(x.drop*FT).toLocaleString()+' ft drop'}
      var p=x.p,k=PI[p.k]||PI.building,o='<b>'+esc(p.n||k[2])+'</b><br>'+esc(k[2]);
      if(p.k==="parking"){if(p.area)o+=' · about '+(p.area/4047).toFixed(p.area>8094?1:2)+' acres'+(p.cap?' · '+esc(p.cap)+' spaces':' · roughly '+Math.round(p.area/28/10)*10+' cars (estimate)');if(p.fee==="yes")o+=' · paid';if(p.acc==="customers")o+=' · resort guests'}
      return o+'<br><span class="mut">Elevation '+ft(hAt(p.c[0],p.c[1]))+'</span>'}
    // toolbar
    ov.querySelector(".m3bar").addEventListener("click",function(ev){var bt=ev.target.closest(".tmseg button");if(!bt)return;var sg=bt.parentNode,k=sg.getAttribute("data-k"),v=bt.getAttribute("data-v");
      if(k==="view"){if(v==="base")baseView();else topView();draw();return}
      sg.querySelectorAll("button").forEach(function(q){q.classList.toggle("on",q===bt)});st[k]=v;
      if(k==="base"){tmat.map=texOf(v);tmat.needsUpdate=true}else if(k==="col"){drawRuns();drawLifts();legend()}draw()});
    return{dispose:function(){window.removeEventListener("resize",size);renderer.dispose();geo.dispose()}};
  }
};
})();
