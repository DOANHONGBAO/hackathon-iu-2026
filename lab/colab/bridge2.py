"""Keeps one connection to the official colab-mcp server open and forwards requests dropped as files:
work/colab/req/N.json {"tool":..., "args":{...}} -> N.out.json. Special tool names: _list, _quit."""
import asyncio, glob, json, os, sys, time
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
D = os.path.dirname(os.path.abspath(__file__)); R = f'{D}/nb2/req'
def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)
async def main():
    async with Client(StdioTransport(sys.executable, ['-c', 'import webbrowser as w; o=w.open_new; w.open_new=lambda u: o(u.replace("/notebooks/empty.ipynb#", "/#create=true&")); from colab_mcp import main; main()']), timeout=3600) as c:
        log('server up, tools:', [t.name for t in await c.list_tools()])
        while True:
            for f in sorted(glob.glob(f'{R}/*.json')):
                if f.endswith('.out.json') or os.path.exists(f[:-5] + '.out.json'): continue
                q = json.load(open(f, encoding='utf-8')); log('call', q['tool'])
                try:
                    if q['tool'] == '_quit': return
                    if q['tool'] == '_list': r = [dict(name=t.name, description=t.description, schema=t.inputSchema) for t in await c.list_tools()]
                    else:
                        x = await c.call_tool(q['tool'], q.get('args', {}), raise_on_error=False)
                        r = dict(error=x.is_error, content=[getattr(p, 'text', str(p)[:500]) for p in x.content])
                except Exception as e: r = dict(error=True, exception=repr(e))
                t = f[:-5] + '.out.tmp'; json.dump(r, open(t, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); os.replace(t, f[:-5] + '.out.json'); log('done', q['tool'], str(r)[:200])
            await asyncio.sleep(0.5)
asyncio.run(main())
