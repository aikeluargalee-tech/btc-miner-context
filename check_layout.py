"""Check the generated site with preinstalled Chrome on GitHub's Ubuntu image."""
from pathlib import Path
import shutil
import subprocess
import tempfile

from miner import ROOT

# Fixed iframe widths also test phone breakpoints when headless Chrome has
# a minimum window width. Only our own generated HTML runs inside the frame.
HARNESS = """<!doctype html>
<meta charset="utf-8">
<iframe id="screen" width="WIDTH" height="1024" src="index.html"></iframe>
<output id="result">waiting</output>
<script>
window.addEventListener('load',()=>{
 const doc=document.querySelector('iframe').contentDocument;
 const $=id=>doc.getElementById(id), result=document.getElementById('result');
 const require=(ok,why)=>{if(!ok)throw Error(why)};
 try{
  const d=JSON.parse($('snapshot').textContent);
  require($('title').textContent.length>0,'empty heading');
  require($('reports').children.length===d.sales.length,'sales count');
  if(d.network){
   $('tabs').children[1].click();
   require($('trendValue').textContent.includes('Hashprice'),'trend selection');
   $('tabs').children[2].click();
   require($('trendValue').textContent.includes('BTC/USD'),'price selection');
  }
  if(d.clock){
   require($('clockChart').children.length===24,'missing hours');
   $('z').children[1].click();
   $('clockChart').children[3].click();
   require($('hourReadout').textContent.startsWith('03:00–03:59 UTC'),'UTC toggle');
   $('z').children[0].click();
   require($('hourReadout').textContent.includes('MYT'),'MYT toggle');
  }
  require(doc.documentElement.scrollWidth<=doc.documentElement.clientWidth+1,'page overflow');
  result.textContent='ok';
 }catch(e){result.textContent=e.message}
});
</script>"""

if __name__=='__main__':
    chrome=shutil.which('google-chrome') or shutil.which('chromium')
    if not chrome:
        raise SystemExit('No Chrome installed for UI smoke checks')
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)
        shutil.copyfile(ROOT/'public/index.html',path/'index.html')
        # srcdoc makes the test self-contained without loosening local-file access.
        import html
        src=html.escape((path/'index.html').read_text(encoding='utf-8'),quote=True)
        for width in (360,768,1240):
            harness=HARNESS.replace('WIDTH',str(width)).replace('src="index.html"',f'srcdoc="{src}"')
            test=path/'test.html'
            test.write_text(harness,encoding='utf-8')
            run=subprocess.run([chrome,'--headless','--disable-gpu','--no-first-run',
                                '--disable-background-networking','--dump-dom',
                                f'--user-data-dir={path}/profile',test.as_uri()],
                               capture_output=True,text=True,timeout=35)
            if run.returncode or '<output id="result">ok</output>' not in run.stdout:
                print(run.stderr[-500:])
                print(run.stdout.split('<output id="result">')[-1][:120])
                raise SystemExit(f'Dashboard check failed at {width}px')
            print(f'Dashboard passed at {width}px')
