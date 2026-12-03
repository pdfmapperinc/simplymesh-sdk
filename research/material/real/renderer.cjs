// Serve only an isolated directory containing public reference assets and synthetic tests.
const fs=require("node:fs"), path=require("node:path"), http=require("node:http");
async function main() {
  const root=fs.realpathSync(process.argv[2]), out=path.resolve(process.argv[3]);
  fs.mkdirSync(out);
  const panel=path.join(__dirname,"renderer.html");
  const puppeteer=require(path.join(root,"node_modules","puppeteer-core"));
  const server=http.createServer((req,res)=>{
    const url=new URL(req.url,"http://localhost");
    const file=url.pathname==="/"?panel:path.resolve(root,"."+decodeURIComponent(url.pathname));
    if((file!==panel&&!file.startsWith(root+path.sep)) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {res.writeHead(404);res.end();return;}
    res.setHeader("Content-Type",({".js":"text/javascript",".html":"text/html",".gltf":"application/json",".png":"image/png"})[path.extname(file)]||"application/octet-stream");
    fs.createReadStream(file).pipe(res);
  });
  await new Promise(ok=>server.listen(0,"127.0.0.1",ok));
  let browser;
  try {
    browser=await puppeteer.launch({executablePath:process.env.CHROME||"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      headless:true,args:["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"]});
    const page=await browser.newPage();
    page.on("pageerror",e=>console.error(e.message));
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.waitForFunction("typeof window.compare === 'function'");
    const report={chrome:await browser.version(),assets:{}};
    for(const name of process.argv.slice(4)) {
      const data=await page.evaluate(name=>window.compare("/"+name),name);
      for(let i=0;i<data.panels.length;i++)fs.writeFileSync(path.join(out,path.basename(name)+"-"+i+".png"),Buffer.from(data.panels[i].split(",")[1],"base64"));
      delete data.panels;
      report.assets[name]=data;
    }
    fs.writeFileSync(path.join(out,"results.json"),JSON.stringify(report,null,1));
  } finally { if(browser)await browser.close();server.close(); }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
