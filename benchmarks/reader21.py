"""Five deterministic local pages. Include worker launch and JSON IPC."""
import asyncio,http.server,json,statistics,subprocess,sys,threading,time
import httpx
class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(.04)
        data=b'<p>local page</p>'*1024
        self.send_response(200)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        try:self.wfile.write(data)
        except OSError:pass
    def log_message(self,*args):pass

async def python():
    sem=asyncio.Semaphore(2)
    async with httpx.AsyncClient(trust_env=False,timeout=2) as client:
        async def read(n):
            async with sem:
                response=await client.get(origin+'/page/'+str(n))
                return len(response.raise_for_status().content)
        return await asyncio.gather(*(read(n) for n in range(5)))

def go(cancel=0):
    data=json.dumps(dict(Version=1,Origin=origin,Cancel=cancel)).encode()
    return json.loads(subprocess.check_output([sys.argv[1]],input=data,timeout=6))

with http.server.ThreadingHTTPServer(('127.0.0.1',0),Site) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin='http://127.0.0.1:'+str(server.server_port)
    try:
        stats={'python':[],'go':[]}
        for i in range(11):
            for mode in list(stats)[::1 if i%2 else -1]:
                start=time.monotonic()
                sizes=asyncio.run(python()) if mode=='python' else [r['Size'] for r in go()]
                if i:stats[mode].append(round(1000*(time.monotonic()-start),2))
                assert sizes==[17408]*5
        assert all(r['Error'] for r in go(10))
        for mode,values in stats.items():print(mode,'ms n=10',statistics.median(values),max(values))
    finally:server.shutdown()
