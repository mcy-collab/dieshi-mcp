"""Bridge an authenticated async MCP session into the synchronous event receiver.

The owner of the MCP session runs this on its loop. Hooks enter on separate
worker threads. No URL, login token or JSON-RPC endpoint comes from a message.
"""
from concurrent.futures import TimeoutError
import threading
import asyncio
from dieshi_plugins.heartwave import READ, WRITE, KEY, KINDS, require


class MCPHeartwave:
    def __init__(self,session,*,granted,timeout=3):
        require(callable(getattr(session,"call_tool",None)) and callable(granted))
        require(type(timeout) in (float,int) and 0<timeout<=10)
        self._loop=asyncio.get_running_loop()
        self._origin=threading.get_ident()
        self._granted=granted
        self._session=session
        self._timeout=timeout
        self._open=threading.Event()
        self._open.set()

    def close(self):
        self._open.clear()

    def _allowed(self):
        if not self._open.is_set() or self._granted() is not True:
            raise PermissionError()

    async def _invoke(self,name,data):
        self._allowed()
        result=await self._session.call_tool(name,data)
        self._allowed()
        # The two deployed house tools return exactly one JSON text item.
        # Reject error bodies, extra items and opaque data rather than logging them.
        require(result.isError is False and len(result.content)==1)
        item=result.content[0]
        require(item.type=="text" and type(item.text) is str and len(item.text)<=32768)
        return item.text

    def __call__(self,name,args):
        require(threading.get_ident()!=self._origin and self._loop.is_running())
        self._allowed()
        require(type(args) is dict)
        data=args.copy()
        require((name==READ and not data) or (name==WRITE and set(data)=={"event_id","text"}
                and type(data["event_id"]) is str and KEY.fullmatch(data["event_id"])
                and data["text"]==KINDS["official.exchange"]))
        fut=asyncio.run_coroutine_threadsafe(self._invoke(name,data),self._loop)
        try:
            return fut.result(timeout=self._timeout)
        except TimeoutError:
            fut.cancel()
            raise
