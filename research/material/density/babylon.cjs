// Render public asymmetric controls on a loopback-only server with Babylon's glTF importer.
const fs=require("node:fs"),path=require("node:path"),http=require("node:http");
async function run() {
 const root=fs.realpathSync(process.argv[2]), out=path.resolve(process.argv[3]);fs.mkdirSync(out);
 const deps=path.join(root,"node_modules");
 const server=http.createServer((req,res)=>{
   if(req.url==="/"){res.setHeader("Content-Type","text/html");res.end('<canvas id="view" width="384" height="384"></canvas><script src="/babylon.js"></script><script src="/loaders.js"></script>');return;}
   const name=req.url.slice(1);let file;
   if(name==="babylon.js") file=path.join(deps,"babylonjs/babylon.js");
   else if(name==="loaders.js")file=path.join(deps,"babylonjs-loaders/babylonjs.loaders.min.js");
   else if(/^[a-z0-9-]+\.glb$/.test(name))file=path.join(root,name);
   if(!file||!fs.existsSync(file)){res.writeHead(404);res.end();return;}
   res.setHeader("Content-Type",name.endsWith(".js")?"application/javascript":"model/gltf-binary");fs.createReadStream(file).pipe(res);
 });
 await new Promise(ok=>server.listen(0,"127.0.0.1",ok));let browser;
 try {
  browser=await require(path.join(deps,"puppeteer-core")).launch({executablePath:process.env.CHROME||"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",headless:true,args:["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"]});
  const page=await browser.newPage();await page.goto("http://127.0.0.1:"+server.address().port);
  await page.waitForFunction(()=>window.BABYLON && BABYLON.SceneLoader.IsPluginForExtensionAvailable(".glb"));
  for(const name of process.argv.slice(4)) {
   const result=await page.evaluate(async name=>{
     const B=BABYLON,cv=document.querySelector("canvas");const e=window.engine||(window.engine=new B.Engine(cv,false,{preserveDrawingBuffer:true,stencil:true,alpha:true}));
     e.setSize(384,384);const scene=new B.Scene(e);scene.useRightHandedSystem=true;
     scene.clearColor=new B.Color4(0,0,0,0);await B.SceneLoader.ImportMeshAsync(null,"/",name+".glb",scene);
     let meshes=scene.meshes.filter(m=>m.getTotalVertices()>0);if(!meshes.length)throw Error("empty scene");
     for(const m of meshes){m.material.unlit=true;m.material.backFaceCulling=false;}
     const bounds=scene.getWorldExtends();const center=bounds.min.add(bounds.max).scale(.5),radius=Math.max(...bounds.max.subtract(bounds.min).asArray())*.57;
     const cam=new B.FreeCamera("camera",center.add(new B.Vector3(0,0,4*radius)),scene);cam.setTarget(center);cam.minZ=.001;cam.mode=B.Camera.ORTHOGRAPHIC_CAMERA;
     cam.orthoLeft=cam.orthoBottom=-radius;cam.orthoRight=cam.orthoTop=radius;
     await scene.whenReadyAsync();scene.render();await e.readPixels(0,0,384,384);const data=cv.toDataURL();scene.dispose();return data;
   },name);
   fs.writeFileSync(path.join(out,name+".png"),Buffer.from(result.split(",")[1],"base64"));
  }
 } finally {if(browser)await browser.close();server.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1});
