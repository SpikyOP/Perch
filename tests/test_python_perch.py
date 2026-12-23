import asyncio
import json
import unittest
from unittest.mock import Mock,patch
import httpx
from PIL import Image
from agent_orchestrator.autonomous_loop import Loop,teaching
from agent_orchestrator.model_router import Router,parse_calls,ProviderError,API
from agent_orchestrator.realtime_voice_client import Voice,setup
from mcp_desktop_server.actuation import path,perform
from mcp_desktop_server.server import validate,SCHEMAS,Desktop
from mcp_desktop_server.transport import Connection
from mcp_desktop_server.perception import Crops,compact
from safety_guard import Guard,Interrupted,needs_confirmation
from prompts.master_mcp_prompt import MASTER_MCP_SYSTEM_PROMPT


class PythonPerch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ui = Mock()
        self.guard = Guard(lambda *_:False,Mock(),Mock())
        self.guard.enabled = True
        self.job = self.guard.begin()
        with patch("agent_orchestrator.model_router.models",return_value=("voice","fast","deep")):
            self.router = Router("inert-marker")
        self.desktop = Desktop(self.ui,self.guard)
        # Legacy direct activation fixtures. Human Mode has its own physical tests.
        self.desktop.human_mode = False
        self.window = compact("window","Document",(0,0,600,500),9)

    async def test_planner_connection_failure_is_sanitized(self):
        def fail(request):
            raise httpx.ConnectError("private diagnostic")
        self.router.transport = httpx.MockTransport(fail)
        with self.assertRaisesRegex(ProviderError,"planner connection failed") as error:
            await self.router.decide(self.router.body("one and two",[],{}))
        self.assertNotIn("private",str(error.exception))

    def test_dictation_scope(self):
        from agent_orchestrator.autonomous_loop import launch_dictation
        self.assertEqual(launch_dictation('Please open Notepad, then type "Hello, world!".'),("Notepad","Hello, world!"))
        for request in ("Don't open Notepad and type hello","Open Terminal and type dir",
                        "Open Notepad and type hello then save","Open Notepad and type x\ny"):
            self.assertIsNone(launch_dictation(request))

    async def simulate_dictation(self,checks,app="Notepad",exe="Notepad"):
        from unittest.mock import AsyncMock
        self.job.hands_free = True
        self.job.wait = lambda seconds:self.job.check()
        self.desktop.driver = Mock()
        self.router.decide = AsyncMock(side_effect=AssertionError("unexpected planner"))
        window = dict(self.window,app=exe,pid=80)
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"), \
             patch("agent_orchestrator.autonomous_loop.asyncio.sleep",new=AsyncMock()), \
             patch("mcp_desktop_server.server.open_app",return_value={"registered_name":app,"executable":exe}) as launch, \
             patch("mcp_desktop_server.server.perception.tree",return_value=[window]), \
             patch("mcp_desktop_server.server.perception.focus_id",return_value=("9",281)), \
             patch("mcp_desktop_server.server.perception.native_editor",return_value=True), \
             patch("mcp_desktop_server.server.perception.editor_matches",side_effect=checks) as compare:
            result = await Loop(self.router,self.desktop,self.ui).run(self.job,f"Open {app} and type hello world.")
            launch.assert_called_once_with(app,self.job,self.ui.status)
            compare.assert_called_with(("9",281),"hello world.")
            self.assertEqual("".join(c.args[0] for c in self.desktop.driver.char.call_args_list),"hello world.")
            return result

    async def test_live_dictation_without_second_connection(self):
        self.assertTrue((await self.simulate_dictation([True,True])).verified)

    async def test_different_editor_name_and_executable(self):
        self.assertTrue((await self.simulate_dictation([True,True],"Example Writer","ewriter")).verified)

    async def test_custom_editor_returns_to_fast_after_single_launch(self):
        from unittest.mock import AsyncMock
        requests = []
        def planner(req):
            body = json.loads(req.content)
            self.assertEqual(body["model"],"fast")
            payload = json.loads(body["messages"][-1]["content"][0]["text"])
            requests.append(payload["observation"])
            return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":"Select an editable field."}}]})
        self.router.transport = httpx.MockTransport(planner)
        window = dict(self.window,app="Canvas",pid=80)
        self.job.hands_free = True
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"), \
             patch("agent_orchestrator.autonomous_loop.asyncio.sleep",new=AsyncMock()), \
             patch("mcp_desktop_server.server.open_app",return_value={"registered_name":"Canvas"}) as launch, \
             patch("mcp_desktop_server.server.perception.tree",return_value=[window]), \
             patch("mcp_desktop_server.server.perception.focus_id",return_value=("9",281)), \
             patch("mcp_desktop_server.server.perception.native_editor",return_value=False):
            await Loop(self.router,self.desktop,self.ui).run(self.job,"Open Canvas and type test")
        launch.assert_called_once()
        self.assertFalse(requests[0]["tool_result"]["typed"])
        self.assertEqual(requests[0]["requested_window"],window)
        self.assertIsNone(self.desktop.driver)

    async def test_reobserve_after_launch_before_any_input(self):
        from unittest.mock import AsyncMock
        before = dict(self.window,app="First",pid=70)
        after = dict(self.window,app="Writer",pid=80)
        self.router.decide = AsyncMock(side_effect=[
            ("",[("open_app",{"app_name":"Writer"}),("mouse_click",{"x":15,"y":33})]),
            ("Writer opened.",[])])
        fake = Mock()
        fake.call.side_effect = [[before],[before],{"registered_name":"Writer"},[after],[after]]
        with patch("agent_orchestrator.autonomous_loop.asyncio.sleep",new=AsyncMock()):
            await Loop(self.router,fake,self.ui).run(self.job,"Open Writer and inspect the toolbar")
        self.assertNotIn("mouse_click",[c.args[1] for c in fake.call.call_args_list])
        self.assertIn("Writer",str(self.router.decide.await_args.args[0]["messages"][-1]))

    async def test_no_replay_after_mismatched_text(self):
        self.assertFalse((await self.simulate_dictation([True,False])).verified)

    async def test_no_typing_into_restored_document(self):
        with self.assertRaises(Interrupted):
            await self.simulate_dictation([False])
        self.desktop.driver.char.assert_not_called()

    def test_single_voice_route(self):
        from agent_orchestrator.model_router import models
        with patch("agent_orchestrator.model_router.Path.is_file",return_value=False), \
             patch.dict("os.environ",{"REALTIME_VOICE_MODEL":"openai/gpt-live-1.2"}):
            self.assertEqual(models()[0],"openai/gpt-realtime-2.1")

    def test_cursor_edges(self):
        from overlay_ui.bridge import pointer_layout
        for point in [(-1920,0),(-1,1079),(-1,0),(-1920,1079)]:
            x,y,cx,cy,bx,by = pointer_layout(point,(-1920,0,0,1080))
            self.assertEqual((x+cx,y+cy),point)
            self.assertTrue(-1920<=x+bx<=-168 and 0<=y+by<=1048)

    def test_cursor_tracks_mouse_actions(self):
        self.job.wait = lambda seconds:self.job.check()
        for action,label in [("mouse_move","Move"),("mouse_drag","Drag"),("mouse_scroll","Scroll"),("mouse_click","Click")]:
            driver = Mock()
            driver.position.return_value = (0,0)
            driver.move.side_effect = lambda point:setattr(driver.position,"return_value",point)
            samples = []
            perform(driver,self.job,action,dict(x=70,y=30,to_x=100,to_y=120,steps=2),
                    "fast",self.job.check,lambda p,l:samples.append((p,l)))
            self.assertEqual(samples[-1],((100,120) if label=="Drag" else (70,30),label))
            from itertools import groupby
            # The action label changes at the same position before button-down.
            moves = [c.args[0] for c in driver.move.call_args_list]
            self.assertEqual([p for p,_ in groupby(p for p,l in samples)],[p for p,_ in groupby(moves)])

    def test_routing(self):
        b = self.router.body("click",[],{})
        self.assertEqual(b["model"],"fast")
        self.assertEqual(b["messages"][0]["content"],MASTER_MCP_SYSTEM_PROMPT)
        self.assertEqual(setup()["session"]["instructions"],MASTER_MCP_SYSTEM_PROMPT)
        self.assertEqual(self.router.body("code",[],{})["reasoning"]["effort"],"high")
        self.assertEqual(self.router.body("click",[],{},image="AQI=")["reasoning"]["effort"],"low")
        self.assertEqual(self.router.body("click",[],{},recovery=True)["model"],"deep")

    def test_cost_routing(self):
        for goal in ("Open Calculator and calculate 125 multiplied by 48.",
                     "Open Chrome and create a new tab.","Open Paint and draw a rectangle.",
                     "Open Visual Studio Code then create a tab",'Type "debug the script"'):
            body = self.router.body(goal,[],{"step":8})
            self.assertEqual((body["model"],body["max_tokens"]),("fast",1024))
            self.assertNotIn("reasoning",body)
        for goal in ("Debug the script","Compare two spreadsheets","Open A then B then C then D"):
            body = self.router.body(goal,[],{})
            self.assertEqual((body["model"],body["max_tokens"]),("deep",1536))
        vision = self.router.body("find",[],{},image="AQI=")
        self.assertEqual((vision["model"],vision["max_tokens"]),("deep",1024))

    def test_context(self):
        b = self.router.body("click",list(range(10)),{})
        self.assertEqual(len(b["messages"]),5)
        self.assertEqual(b["messages"][1]["content"],"7")
        with self.assertRaises(ProviderError):
            self.router.body("goal",[],{"large":"a"*201000})

    async def test_fake_http(self):
        def response(req):
            self.assertEqual(str(req.url),API)
            self.assertNotIn(b"inert-marker",req.content)
            self.assertEqual(req.headers["Authorization"],"Bearer inert-marker")
            return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":"OK"}}]})
        self.router.transport = httpx.MockTransport(response)
        self.assertEqual(await self.router.decide(self.router.body("click",[],{})),("OK",[]))

    def streaming(self,frames,failure=None):
        self.sent_plans = []
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b": OPENROUTER PROCESSING\r\n\r\n"
                for frame in frames:
                    body = frame if isinstance(frame,str) else json.dumps(frame,ensure_ascii=False)
                    data = ("data: "+body+"\r\n\r\n").encode()
                    for i in range(0,len(data),3):
                        yield data[i:i+3]
                if failure:
                    raise failure
        def send(req):
            self.assertEqual(str(req.url),API)
            self.assertTrue(json.loads(req.content)["stream"])
            self.sent_plans.append(json.loads(req.content)["model"])
            return httpx.Response(200,headers={"content-type":"text/event-stream; charset=utf-8"},stream=Stream())
        self.router.transport = httpx.MockTransport(send)

    @staticmethod
    def piece(delta,finish=None):
        return dict(id="plan",choices=[dict(index=0,delta=delta,finish_reason=finish)])

    def test_http_requests_single_step(self):
        for goal in ("Open Calculator and calculate 125 multiplied by 48","Debug the script"):
            body = self.router.body(goal,[],{})
            self.assertIs(body["parallel_tool_calls"],False)
            payload = json.loads(body["messages"][-1]["content"][0]["text"])
            self.assertIn("single tool call",payload["turn_rule"])

    async def test_bad_action_numbers_discard_whole_stream(self):
        for numbers,hint in [([0,1,2,3,4],"more than four"),([0,2],"skipped"),
                             ([0,None],"invalid"),([False],"invalid"),([-1],"invalid")]:
            calls = [dict(index=i,id="id"+str(i),type="function",
                          function=dict(name="mouse_click",arguments='{"x":1,"y":2,"button":"left"}'))
                     for i in numbers]
            self.streaming([self.piece({"tool_calls":calls},"tool_calls"),"[DONE]"])
            with self.assertRaisesRegex(ProviderError,hint):
                await self.router.decide(self.router.body("click",[],{}))
            self.assertEqual(self.sent_plans,["fast"])

    async def test_streamed_tool_fragments(self):
        first = dict(index=0,id="x",type="function",function=dict(name="open_app",arguments='{"app_name":"'))
        second = dict(index=0,function=dict(arguments='Éditeur"}'))
        self.streaming([self.piece({"tool_calls":[first]}),self.piece({"tool_calls":[second]}),
                        self.piece({},"tool_calls"),dict(choices=[],usage={}),"[DONE]"])
        self.assertEqual(await self.router.decide(self.router.body("open and type",[],{})),
                         ("",[("open_app",{"app_name":"Éditeur"})]))
        self.assertEqual(self.sent_plans,["fast"])

    async def test_streamed_routine_answer(self):
        self.streaming([self.piece({"content":"go"}),self.piece({"content":"od"},"stop"),"[DONE]"])
        self.assertEqual(await self.router.decide(self.router.body("look",[],{})),("good",[]))
        self.assertEqual(self.sent_plans,["fast"])

    async def test_openrouter_usage_repeats_finish(self):
        for goal,model in (("Open Calculator and calculate 125 multiplied by 48","fast"),("debug the script","deep")):
            end = self.piece({"role":"assistant","content":""},"stop")
            self.streaming([self.piece({"content":"Done"}),end,dict(end,usage={"total_tokens":42}),"[DONE]"])
            self.assertEqual(await self.router.decide(self.router.body(goal,[],{})),("Done",[]))
            self.assertEqual(self.sent_plans,[model])

    async def test_openrouter_usage_does_not_duplicate_tool(self):
        action = dict(index=0,id="abc",type="function",function=dict(name="open_app",arguments='{"app_name":"Calculator"}'))
        end = self.piece({"role":"assistant","content":""},"tool_calls")
        self.streaming([self.piece({"tool_calls":[action]}),end,dict(end,usage={"total_tokens":42}),"[DONE]"])
        self.assertEqual(await self.router.decide(self.router.body("open Calculator",[],{})),
                         ("",[("open_app",{"app_name":"Calculator"})]))
        self.assertEqual(self.sent_plans,["fast"])

    async def test_usage_cannot_add_actions_or_change_finish(self):
        end = self.piece({"content":"done"},"stop")
        valid = dict(self.piece({},"stop"),usage={})
        for extra in (self.piece({"content":"more"},"stop"),self.piece({},"tool_calls"),
                      self.piece({"tool_calls":[{"index":0}]},"stop"),self.piece({"refusal":"no"},"stop"),
                      dict(valid,id="another"),dict(valid,choices=valid["choices"]*2)):
            self.streaming([end,dict(extra,usage={"total_tokens":42}),"[DONE]"])
            with self.assertRaises(ProviderError):
                await self.router.decide(self.router.body("look",[],{}))
        for frames in ([end,valid,valid,"[DONE]"],[end,valid],[end,valid,end,"[DONE]"]):
            self.streaming(frames)
            with self.assertRaises(ProviderError):
                await self.router.decide(self.router.body("look",[],{}))

    async def test_incomplete_or_mixed_stream_never_acts(self):
        action = dict(index=0,id="x",type="function",function=dict(name="open_app",arguments='{"app_name":"Writer"}'))
        ready = self.piece({"tool_calls":[action]},"tool_calls")
        for frames in ([ready],[ready,{"error":{"message":"private"}},"[DONE]"],
                       [ready,ready,"[DONE]"],[self.piece({"tool_calls":[action]}),"[DONE]"],
                       [self.piece({}),dict(ready,id="different"),"[DONE]"],["private","[DONE]"]):
            self.streaming(frames)
            desktop = Mock()
            desktop.call.return_value = [self.window]
            with self.assertRaises(ProviderError) as exc:
                await Loop(self.router,desktop,self.ui).run(self.job,"Open Writer and type")
            self.assertNotIn("private",str(exc.exception))
            desktop.call.assert_called_once_with(self.job,"os_get_accessibility_tree",active_window_only=True)
            self.assertEqual(len(self.sent_plans),1)

    async def test_interrupted_stream_reports_stage_without_replay(self):
        self.streaming([self.piece({"content":"partial"})],httpx.RemoteProtocolError("private"))
        with self.assertRaisesRegex(ProviderError,"RemoteProtocolError during response") as exc:
            await self.router.decide(self.router.body("calculate and display",[],{}))
        self.assertNotIn("private",str(exc.exception))
        self.assertEqual(len(self.sent_plans),1)

    async def test_stream_cancel_closes_transport(self):
        started,closed = asyncio.Event(),asyncio.Event()
        class Block(httpx.AsyncByteStream):
            async def __aiter__(self):
                started.set()
                await asyncio.Event().wait()
                yield b""
            async def aclose(self):
                closed.set()
        self.router.transport = httpx.MockTransport(lambda req:httpx.Response(200,stream=Block()))
        task = asyncio.create_task(self.router.decide(self.router.body("click",[],{})))
        await asyncio.wait_for(started.wait(),2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(closed.is_set())

    async def test_failure_before_headers_keeps_protocol_and_redacts_details(self):
        for family,protocol,failure,expected in (
            ("http11","HTTP/1.1",httpx.RemoteProtocolError("Server disconnected without sending a response. private"),"peer disconnected"),
            ("http2","HTTP/2",httpx.RemoteProtocolError("StreamReset private"),"stream reset"),
            ("http2","HTTP/2",httpx.ConnectError("private"),"connection lost")):
            sent = []
            async def fail(request):
                sent.append(1)
                await request.extensions["trace"](family+".send_request_headers.started",{"request":request})
                raise failure
            self.router.transport = httpx.MockTransport(fail)
            with self.assertRaises(ProviderError) as caught:
                await self.router.decide(self.router.body("open and calculate",[],{}))
            self.assertIn(protocol+" "+expected+" before response headers",str(caught.exception))
            self.assertNotIn("private",str(caught.exception))
            self.assertNotIn("inert-marker",str(caught.exception))
            self.assertEqual(sent,[1])

    async def test_http2_optional_before_first_send(self):
        for available in (True,False):
            self.streaming([self.piece({"content":"ok"},"stop"),"[DONE]"])
            with patch("agent_orchestrator.model_router.find_spec",return_value=object() if available else None), \
                 patch("agent_orchestrator.model_router.httpx.AsyncClient",wraps=httpx.AsyncClient) as client:
                self.assertEqual(await self.router.decide(self.router.body("look",[],{})),("ok",[]))
                self.assertEqual(client.call_args.kwargs["http2"],available)
                self.assertEqual(len(self.sent_plans),1)

    async def test_http402(self):
        self.router.transport = httpx.MockTransport(lambda req:httpx.Response(402,text="private"))
        with self.assertRaisesRegex(ProviderError,"402"):
            await self.router.decide({})

    async def test_budget_reasons_are_redacted_and_never_replayed(self):
        for reason,delay,hint in [
                ("weight_exceeds_budget","15","Request exceeds budget"),
                ("in_flight_budget_exhausted","17","Wait 17 s"),
                ("in_flight_budget_exhausted","private","Wait for active requests"),
                ("private","3","Budget declined")]:
            self.router.hold_until = 0
            error = dict(message="private",metadata=dict(reason=reason))
            send = Mock(return_value=httpx.Response(402,json={"error":error},headers={"Retry-After":delay}))
            self.router.transport = httpx.MockTransport(send)
            with self.assertRaisesRegex(ProviderError,hint) as caught:
                await self.router.decide(self.router.body("open and calculate",[],{}))
            self.assertNotIn("private",str(caught.exception))
            send.assert_called_once()

    async def test_hold_blocks_both_models_and_expires_without_replay(self):
        from agent_orchestrator.model_router import BudgetHold
        error = {"metadata":{"reason":"in_flight_budget_exhausted"}}
        send = Mock(side_effect=[httpx.Response(402,json={"error":error},headers={"Retry-After":"120"}),
                                 httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]})])
        self.router.transport = httpx.MockTransport(send)
        now = [1000]
        with patch("agent_orchestrator.model_router.time") as clock:
            clock.monotonic.side_effect = lambda:now[0]
            with self.assertRaises(BudgetHold):
                await self.router.decide(self.router.body("click",[],{}))
            self.assertEqual(self.router.remaining(),120)
            now[0] += 119.7
            self.assertEqual(self.router.remaining(),1)
            with self.assertRaises(BudgetHold):
                await self.router.decide(self.router.body("debug",[],{}))
            now[0] += 1
            self.assertEqual(self.router.remaining(),0)
            send.assert_called_once()
            self.assertEqual(await self.router.decide(self.router.body("look",[],{})),("ok",[]))
            self.assertEqual(send.call_count,2)

    def test_hold_stops_voice_and_blocks_new_work(self):
        from perch import Control
        c = Control()
        self.addCleanup(c.thread.close)
        c.router,c.ui,c.guard,c.live = self.router,self.ui,self.guard,True
        c.session = Mock()
        session = c.session
        with patch.object(self.router,"remaining",return_value=120):
            c.pause_for_hold(c.epoch)
            session.cancel.assert_called_once()
            self.assertFalse(c.live)
            self.assertFalse(c.submit("click"))
            c.toggle()
            self.ui.question.assert_not_called()

    async def test_astra_preconnect_retry_only(self):
        body = self.router.body("debug the script",[],{})
        attempts = []
        def request(req):
            attempts.append(json.loads(req.content)["model"])
            if len(attempts)==1:
                raise httpx.ConnectError("offline")
            return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]})
        self.router.transport = httpx.MockTransport(request)
        self.assertEqual(await self.router.decide(body),("ok",[]))
        self.assertEqual(attempts,["deep","deep"])

    async def test_no_replay_after_possible_transmission_or_tls_error(self):
        import ssl
        tls = httpx.ConnectError("private")
        tls.__cause__ = ssl.SSLError("private")
        for failure in [tls,httpx.ReadTimeout("private"),httpx.WriteError("private")]:
            request = Mock(side_effect=failure)
            self.router.transport = httpx.MockTransport(request)
            with self.assertRaises(ProviderError) as error:
                await self.router.decide({})
            self.assertNotIn("private",str(error.exception))
            request.assert_called_once()

    async def test_report_rejection_preserves_next_turn(self):
        from unittest.mock import AsyncMock
        for phase in ("result","summary"):
            dispatch = AsyncMock(return_value="Action sent")
            voice = Voice(self.router,self.ui,Mock(),dispatch)
            voice.ws = AsyncMock()
            await voice.plan_and_report("task","Example",0)
            ack = dict(type="conversation.item.created",item=dict(type="function_call_output",call_id="task"))
            if phase=="summary":
                await voice.event(ack)
            await voice.event(dict(type="error",error=dict(event_id="perch_"+phase+"_0",
                              code="invalid_value",message="private",param="response.instructions")))
            self.assertNotIn("private",str(self.ui.status.call_args))
            await voice.event(ack)
            self.assertFalse(voice.eligible)
            await voice.event(dict(type="input_audio_buffer.speech_started"))
            await voice.event(dict(type="input_audio_buffer.speech_stopped"))
            await voice.event(dict(type="response.created",response={"id":"next"}))
            self.assertEqual(voice.active,"next")
            dispatch.assert_awaited_once()

    async def test_barge_in_discards_delayed_ack(self):
        from unittest.mock import AsyncMock
        voice = Voice(self.router,self.ui,Mock(),AsyncMock(return_value="ok"))
        voice.ws = AsyncMock()
        await voice.plan_and_report("task","Example",0)
        await voice.event(dict(type="input_audio_buffer.speech_started"))
        await voice.event(dict(type="conversation.item.added",item=dict(type="function_call_output",call_id="task")))
        voice.ws.send.assert_awaited_once()
        with self.assertRaisesRegex(ProviderError,"Voice stream · insufficient_quota"):
            await voice.event(dict(type="error",error=dict(code="insufficient_quota")))

    def test_switch_requires_explicit_app_and_current_target(self):
        self.job.destination = dict(self.window,app="Writer",pid=80)
        self.job.observation = [self.job.destination]
        self.job.goal = "Open Writer and open Viewer"
        with patch("mcp_desktop_server.server.sys.platform","win32"), \
             patch("mcp_desktop_server.server.perception.tree",return_value=self.job.observation) as tree, \
             patch("mcp_desktop_server.server.open_app",return_value={"dispatched":True}) as launch:
            self.desktop.call(self.job,"open_app",app_name="Viewer")
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"open_app",app_name="Other")
            tree.return_value = []
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"open_app",app_name="Viewer")
            launch.assert_called_once()

    async def test_live_handshake_rejection(self):
        from websockets.exceptions import InvalidStatusCode
        self.router.voice = "openai/gpt-live-1.2"
        for code,hint in [(400,"model"),(401,"key"),(402,"credits"),(403,"workspace"),
                          (404,"route"),(407,"proxy"),(429,"quota"),(503,"later")]:
            with self.subTest(status=code),patch("agent_orchestrator.realtime_voice_client.Direct") as direct:
                voice = Voice(self.router,self.ui,Mock(),Mock())
                voice.sound = Mock()
                direct.return_value.__aenter__.side_effect = InvalidStatusCode(code,{"private":"hidden"})
                with self.assertRaises(ProviderError) as failure:
                    await voice.run()
                msg = str(failure.exception)
                self.assertIn(f"HTTP {code}",msg)
                self.assertIn(hint,msg)
                self.assertNotIn("hidden",msg)
                self.assertNotIn("inert-marker",msg)
                self.assertIn("model=openai%2Fgpt-live-1.2",direct.call_args.args[0])
                direct.assert_called_once()
                voice.sound.stream.assert_not_called()

    async def test_live_wait_blocks_only_voice_and_never_reconnects(self):
        from websockets.exceptions import InvalidStatusCode
        from websockets.datastructures import Headers
        for code in (402,429):
            clock = Mock()
            clock.monotonic.return_value = 1000
            self.router.live_until = 0
            with patch("agent_orchestrator.realtime_voice_client.Direct") as direct, \
                 patch("agent_orchestrator.realtime_voice_client.time",clock), \
                 patch("agent_orchestrator.model_router.time",clock):
                voice = Voice(self.router,self.ui,Mock(),Mock())
                voice.sound = Mock()
                direct.return_value.__aenter__.side_effect = InvalidStatusCode(
                    code,Headers({"retry-after":"120","Private":"hidden"}))
                with self.assertRaisesRegex(ProviderError,f"HTTP {code}"):
                    await voice.run()
                self.assertEqual(self.router.live_remaining(),120)
                self.assertEqual(self.router.remaining(),0)
                with self.assertRaisesRegex(ProviderError,"no request sent"):
                    await Voice(self.router,self.ui,Mock(),Mock()).run()
                clock.monotonic.return_value = 1120
                self.assertEqual(self.router.live_remaining(),0)
                direct.assert_called_once()
                voice.sound.stream.assert_not_called()

    async def test_live_wait_ignores_ambiguous_or_private_values(self):
        from websockets.datastructures import Headers
        from websockets.exceptions import InvalidStatusCode
        for values in ([],["0"],["-4"],["private"],["4","9"],["1234567"]):
            with patch("agent_orchestrator.realtime_voice_client.Direct") as direct:
                headers = Headers([("Retry-After",v) for v in values])
                direct.return_value.__aenter__.side_effect = InvalidStatusCode(402,headers)
                with self.assertRaisesRegex(ProviderError,"HTTP 402") as error:
                    await Voice(self.router,self.ui,Mock(),Mock()).run()
                self.assertNotIn("private",str(error.exception))
                self.assertEqual(self.router.live_remaining(),0)

    async def test_connect_timeout_never_opens_mic(self):
        with patch("agent_orchestrator.realtime_voice_client.Direct") as direct:
            direct.return_value.__aenter__.side_effect = asyncio.TimeoutError("private")
            voice = Voice(self.router,self.ui,Mock(),Mock())
            voice.sound = Mock()
            with self.assertRaisesRegex(ProviderError,"WebSocket connection"):
                await voice.run()
            voice.sound.stream.assert_not_called()
            direct.assert_called_once()

    async def test_mic_startup_timeout_before_listening(self):
        from unittest.mock import AsyncMock
        voice = Voice(self.router,self.ui,Mock(),Mock())
        voice.sound.sent.get = AsyncMock(side_effect=asyncio.TimeoutError())
        voice.ws = AsyncMock()
        with self.assertRaisesRegex(ProviderError,"No microphone audio after 8 s"):
            await voice.pump()
        self.ui.status.assert_not_called()
        voice.ws.send.assert_not_called()

    async def test_first_buffer_has_longer_grace_and_no_false_ready(self):
        from unittest.mock import AsyncMock
        voice = Voice(self.router,self.ui,Mock(),Mock())
        voice.sound.sent.get = AsyncMock(side_effect=[bytes(1920),asyncio.TimeoutError()])
        voice.ws = AsyncMock()
        async def sent(data):
            self.ui.status.assert_not_called()
        voice.ws.send.side_effect = sent
        with patch("agent_orchestrator.realtime_voice_client.asyncio.wait_for",wraps=asyncio.wait_for) as wait:
            with self.assertRaisesRegex(ProviderError,"Microphone stream stalled"):
                await voice.pump()
            self.assertEqual([call.args[1] for call in wait.await_args_list],[8,2,2])
        voice.ws.send.assert_awaited_once()
        self.ui.status.assert_called_once_with("Listening · speak to interrupt",self.router.voice)

    async def test_upload_timeout_before_listening_no_replay(self):
        from unittest.mock import AsyncMock
        voice = Voice(self.router,self.ui,Mock(),Mock())
        voice.sound.enqueue(bytes(1920))
        voice.ws = AsyncMock()
        voice.ws.send.side_effect = asyncio.TimeoutError()
        with self.assertRaisesRegex(ProviderError,"microphone upload"):
            await voice.pump()
        voice.ws.send.assert_awaited_once()
        self.ui.status.assert_not_called()

    async def test_realtime_startup_with_notices(self):
        from unittest.mock import AsyncMock
        self.router.voice = "openai/gpt-realtime-2.1"
        with patch("agent_orchestrator.realtime_voice_client.Direct") as direct:
            ws = direct.return_value.__aenter__.return_value
            ws.recv = AsyncMock(side_effect=[
                b'\xef\xbb\xbf{"type":"relay.notice"}','{"type":"session.created"}',
                '{"type":"rate_limits.updated"}','{"type":"transport.info"}',
                '{"type":"session.updated"}'])
            ws.send = AsyncMock()
            voice = Voice(self.router,self.ui,Mock(),Mock())
            voice.sound = Mock()
            def device():
                self.assertEqual(ws.recv.await_count,5)
                from contextlib import nullcontext
                return nullcontext()
            voice.sound.stream.side_effect = device
            voice.listen = AsyncMock()
            voice.pump = AsyncMock()
            await voice.run()
            voice.sound.stream.assert_called_once()
            ws.send.assert_awaited_once()
            self.assertEqual(json.loads(ws.send.await_args.args[0])["type"],"session.update")

    async def test_setup_rejects_before_opening_mic(self):
        from unittest.mock import AsyncMock
        self.router.voice = "openai/gpt-realtime-2.1"
        for packet,hint in [
            ({"type":"error","error":{"code":"invalid_value","param":"session.tools[1].private","message":"private"}},"invalid_value · session.tools"),
            ({"type":"session.updated","error":{"code":"private"}},"provider error"),
            ({"type":"response.created"},"Unexpected turn"),
            ({"type":"session.closed"},"session.closed"),
            ({"foo":"private"},"Missing event type")]:
            with self.subTest(hint=hint),patch("agent_orchestrator.realtime_voice_client.Direct") as direct:
                ws = direct.return_value.__aenter__.return_value
                ws.recv = AsyncMock(side_effect=['{"type":"session.created"}',json.dumps(packet)])
                ws.send = AsyncMock()
                voice = Voice(self.router,self.ui,Mock(),Mock())
                voice.sound = Mock()
                with self.assertRaises(ProviderError) as failure:
                    await voice.run()
                self.assertIn(hint,str(failure.exception))
                self.assertIn("session.updated",str(failure.exception))
                self.assertNotIn("private",str(failure.exception))
                voice.sound.stream.assert_not_called()

    async def test_notices_never_grant_readiness(self):
        from unittest.mock import AsyncMock
        from agent_orchestrator.realtime_voice_client import await_ready
        ws = AsyncMock()
        ws.recv.return_value = '{"type":"relay.notice"}'
        with self.assertRaisesRegex(ProviderError,"Too many notices before session.started"):
            await await_ready(ws,"session.started")
        self.assertEqual(ws.recv.await_count,12)

    def test_crop(self):
        im = Image.new("RGB",(2000,1200))
        c = Crops()
        first = c.encode(im,(5,8),1)
        self.assertTrue(first["changed"])
        self.assertLessEqual(first["size"][0],768)
        self.assertLessEqual(first["size"][1],432)
        self.assertNotIn("jpeg",c.encode(im,(5,8),1))
        self.assertIn("jpeg",c.encode(im,(6,8),1))

    def test_guard(self):
        for name in ("mouse_drag","mouse_click","keyboard_type","shell_exec"):
            self.assertTrue(needs_confirmation(name,{},self.window))
        self.assertTrue(needs_confirmation("keyboard_hotkey",{"keys":["enter"]},None))
        self.assertTrue(teaching("show me where to send"))
        self.guard.movement(5,10)
        self.guard.movement(90,80)
        self.assertTrue(self.job.cancel.is_set())

    def test_live_shortcut_no_dialog(self):
        self.job.hands_free = True
        self.job.goal = "Open a new chat in Codex"
        self.job.wait = lambda seconds:self.job.check()
        window = dict(self.window,app="Codex",pid=80)
        self.job.destination = window
        self.guard.confirm = Mock(return_value=False)
        self.desktop.driver = Mock()
        with patch("mcp_desktop_server.server.perception.tree",return_value=[window]), \
             patch("mcp_desktop_server.server.perception.focus_id",return_value=("9",281)):
            result = self.desktop.call(self.job,"keyboard_hotkey",keys=["ctrl","n"])
        self.guard.confirm.assert_not_called()
        self.assertTrue(result["dispatched"])
        self.assertEqual(self.desktop.driver.key.call_count,4)

    def keypad(self):
        win = dict(self.window,app="ExampleMath",name="Arithmetic",pid=400,win32=True)
        labels = "Zero One Two Three Four Five Six Seven Eight Nine Plus Minus Multiply Divide Equals".split()
        nodes = [win]+[compact("ButtonControl",label,(i*32,20,30,30),9) for i,label in enumerate(labels)]
        self.job.observation = nodes
        self.job.live_session = self.job.hands_free = True
        self.job.goal = "Open Calculator and calculate 125 multiplied by 48."
        self.job.wait = lambda seconds:self.job.check()
        self.guard.confirm = Mock(return_value=True)
        return nodes

    def test_hands_free_keypad_sequence_without_review(self):
        nodes = self.keypad()
        actions = []
        def activate(hwnd,request):
            job,node,pos,check = request
            check(pos)
            actions.append(node["name"])
            return True
        with patch("mcp_desktop_server.server.perception.tree",return_value=nodes), \
             patch("mcp_desktop_server.server.perception.still_foreground",return_value=True), \
             patch("mcp_desktop_server.server.perception.hosted_controls",side_effect=activate):
            for i in (1,2,5,12,4,8,14):
                node = nodes[i+1]
                self.desktop.call(self.job,"mouse_click",x=node["cx"],y=node["cy"],button="left")
        self.assertEqual(actions,"One Two Five Multiply Four Eight Equals".split())
        self.guard.confirm.assert_not_called()
        self.assertIsNone(self.desktop.driver)

    def test_keypad_is_not_a_pin_pad_or_general_click_permission(self):
        from safety_guard import live_routine
        nodes = self.keypad()
        def allowed(node):
            return live_routine(self.job,"mouse_click",{"button":"left"},node,nodes[0])
        self.assertFalse(allowed(nodes[10]))
        self.assertFalse(allowed(nodes[11]))
        self.assertFalse(allowed(dict(nodes[1],name="Send")))
        self.job.goal = "Verify my PIN 125*48"
        self.assertFalse(allowed(nodes[2]))
        self.job.goal = "Calculate 125*48"
        self.job.observation = nodes[:11]
        self.assertFalse(allowed(nodes[2]))

    def test_hands_free_stops_instead_of_prompting(self):
        self.keypad()
        with self.assertRaises(Interrupted):
            self.desktop.call(self.job,"request_user_confirmation",action_summary="Approve?")
        self.assertTrue(self.job.cancel.is_set())
        self.guard.confirm.assert_not_called()

    def test_live_start_has_no_modal(self):
        from perch import Control
        control = Control()
        self.addCleanup(control.thread.close)
        control.guard,control.router,control.ui = self.guard,self.router,self.ui
        control.desktop = self.desktop
        control.ui.guide_mode.return_value = False
        with patch("perch.asyncio.run_coroutine_threadsafe") as schedule:
            control.toggle()
            schedule.call_args.args[0].close()
        control.ui.question.assert_not_called()
        self.assertTrue(control.live and control.hands_free)
        control.stop()
        self.assertFalse(control.live)

    def test_voice_actions_across_apps(self):
        from safety_guard import live_routine
        self.job.hands_free = True
        self.job.goal = "Open a new document and type hello in the editor"
        win = dict(self.window,app="ExampleEditor")
        self.assertTrue(live_routine(self.job,"keyboard_type",{"text":"Hello"},win,win))
        self.assertTrue(live_routine(self.job,"keyboard_hotkey",{"keys":["ctrl","n"]},win,win))
        self.assertFalse(live_routine(self.job,"keyboard_type",{"text":"other text"},win,win))
        self.assertFalse(live_routine(self.job,"keyboard_hotkey",{"keys":["enter"]},win,win))
        for label in ("Send","Buy","Delete","Post","Save","Submit","Settings"):
            self.assertFalse(live_routine(self.job,"mouse_click",{"button":"left"},dict(role="button",name=label),win))
        self.assertFalse(live_routine(self.job,"shell_exec",{},win,win))
        self.job.external = True
        self.assertFalse(live_routine(self.job,"keyboard_type",{"text":"Hello"},win,win))

    def test_registered_app_match(self):
        from mcp_desktop_server.actuation import match_app
        catalog = [("Example Editor","suite!editor",None),("Example Viewer","suite!viewer",None)]
        self.assertEqual(match_app(catalog,"editor"),catalog[0])
        self.assertIsNone(match_app(catalog,"Example"))
        self.assertIsNone(match_app(catalog,"editor --flag"))
        self.assertIsNone(match_app([("Example","bad","https://invalid")],"Example"))

    def test_launch_requires_foreground_identity(self):
        from agent_orchestrator.autonomous_loop import matches_launch
        self.assertTrue(matches_launch([dict(self.window,app="Editor")],"Editor","Example Editor"))
        self.assertFalse(matches_launch([dict(self.window,app="Other",name="Editor")],"Editor","Example Editor"))
        self.assertFalse(matches_launch([],"Editor","Example Editor"))

    def submitted_job(self,goal,review=False):
        from perch import Control
        control = Control()
        self.addCleanup(control.thread.close)
        control.guard,control.router,control.ui = self.guard,self.router,self.ui
        control.desktop = self.desktop
        self.ui.guide_mode.return_value = False
        with patch("perch.asyncio.run_coroutine_threadsafe") as schedule:
            self.assertTrue(control.submit(goal,review=review))
            schedule.call_args.args[0].close()
        job = self.guard.job
        job.goal = goal
        return job

    def test_run_launch_without_prompt(self):
        for app,goal in (("Calculator","Open Calculator and calculate 125 multiplied by 48."),
                         ("Editor","Launch Editor")):
            self.job = self.submitted_job(goal)
            self.assertTrue(self.job.hands_free)
            self.assertFalse(hasattr(self.job,"realtime_steps"))
            self.ui.question.assert_not_called()
            self.simulate_registered_launch(app)

    def test_run_stops_on_sensitive_steps_without_dialog(self):
        job = self.submitted_job("Open Editor")
        self.guard.confirm = Mock()
        with self.assertRaises(Interrupted):
            job.ask("Share image?")
        self.guard.confirm.assert_not_called()
        self.assertTrue(job.cancel.is_set())

    def test_optional_text_review(self):
        self.ui.question.return_value = True
        job = self.submitted_job("Open Editor",review=True)
        self.ui.question.assert_called_once()
        self.assertFalse(job.hands_free)
        self.guard.confirm = Mock(return_value=False)
        with self.assertRaises(Interrupted):
            job.ask("Open Editor?")
        self.guard.confirm.assert_called_once()

    def test_run_denies_unrequested_or_negated_launch(self):
        for goal in ("Open EditorTools","Don't open Editor"):
            self.job = self.submitted_job(goal)
            with self.assertRaises(Interrupted):
                self.simulate_registered_launch("Editor")
            self.guard.confirm.assert_not_called()

    def test_live_launch_uses_registration_without_approval_window(self):
        self.job.hands_free = True
        self.job.goal = "Open Editor"
        self.simulate_registered_launch("Editor")

    def simulate_registered_launch(self,app):
        import types
        from mcp_desktop_server.actuation import open_app
        entry = Mock(Name=app,Path="suite!editor")
        entry.ExtendedProperty.side_effect = lambda field:"suite!editor" if field.endswith(".ID") else None
        folder = Mock()
        folder.Items.return_value = [entry]
        folder.ParseName.return_value = entry
        dispatch = Mock()
        dispatch.return_value.NameSpace.return_value = folder
        modules = {"pythoncom":Mock(),"win32gui":Mock(),"win32com.client":types.SimpleNamespace(Dispatch=dispatch)}
        self.guard.confirm = Mock(return_value=False)
        self.job.wait = lambda seconds:self.job.check()
        with patch.dict("sys.modules",modules):
            result = open_app(app,self.job,self.ui.status)
        self.ui.status.assert_called_with("Opening directly through Windows · "+app)
        self.assertTrue(result["dispatched"])
        self.guard.confirm.assert_not_called()
        entry.InvokeVerb.assert_called_once_with()

    def test_registration_identity(self):
        from mcp_desktop_server.perception import registered_owner
        with patch("mcp_desktop_server.perception.process_identity",return_value=("A/Editor.exe","suite!writer")):
            self.assertTrue(registered_owner(12,("suite!Writer",None)))
            self.assertFalse(registered_owner(12,("suite!reader",None)))
            self.assertTrue(registered_owner(12,("Editor","a/editor.exe")))
            self.assertFalse(registered_owner(12,("Editor","b/editor.exe")))

    def test_hosted_process_requires_one_owner(self):
        from mcp_desktop_server.perception import window_owner
        gui,proc = Mock(),Mock()
        gui.GetClassName.side_effect = lambda h:"ApplicationFrameWindow" if h==1 else "Windows.UI.Core.CoreWindow"
        proc.GetWindowThreadProcessId.side_effect = lambda h:(0,h+10)
        with patch.dict("sys.modules",{"win32gui":gui,"win32process":proc}):
            for children,expected in [([],None),([2],12),([2,3],None)]:
                gui.EnumChildWindows.side_effect = lambda h,fn,arg:[fn(c,arg) for c in children]
                self.assertEqual(window_owner(1),expected)

    def test_focus_recovery_never_guesses_or_overrides_switch(self):
        from mcp_desktop_server.perception import focus_registered
        gui = Mock()
        gui.GetForegroundWindow.return_value = self.job.launch_origin = 10
        gui.GetWindow.return_value = 0
        self.job.registration = ("suite!app",None)
        with patch.dict("sys.modules",{"win32gui":gui}), \
             patch("mcp_desktop_server.perception.window_owner",return_value=22), \
             patch("mcp_desktop_server.perception.registered_owner",return_value=True), \
             patch("mcp_desktop_server.perception.focus") as focus:
            gui.EnumWindows.side_effect = lambda fn,arg:[fn(h,arg) for h in (1,2)]
            self.assertFalse(focus_registered(self.job))
            gui.EnumWindows.side_effect = lambda fn,arg:fn(1,arg)
            gui.GetForegroundWindow.return_value = 11
            self.assertFalse(focus_registered(self.job))
            focus.assert_not_called()
            gui.GetForegroundWindow.return_value = 10
            self.assertTrue(focus_registered(self.job))
            focus.assert_called_once_with(1)

    def test_panel_placement(self):
        from overlay_ui.bridge import placement
        panel = (40,30,640,310)
        main = (0,0,1920,1080)
        self.assertEqual(placement(panel,[main],(900,0,1400,700),[]),(40,30))
        self.assertLess(placement(panel,[main,(-1920,0,0,1080)],main,[])[0],0)
        x,y = placement(panel,[main],main,[(100,100),(500,170)])
        self.assertTrue(x>=532 or y>=202)

    def test_block_obscured_click_before_dispatch(self):
        node = dict(self.window,app="Writer",pid=6,win32=True)
        self.job.wait = lambda seconds:self.job.check()
        self.guard.confirm = Mock(return_value=True)
        self.desktop.driver = Mock()
        with patch("mcp_desktop_server.server.perception.tree",return_value=[node]), \
             patch("mcp_desktop_server.server.perception.still_foreground",return_value=False):
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"mouse_click",x=100,y=100,button="left")
        self.desktop.driver.button.assert_not_called()

    async def test_live_codex_evidence_and_followup(self):
        from unittest.mock import AsyncMock
        window = dict(self.window,app="Codex",pid=80)
        evidence = [window,dict(name="What should we build?"),dict(name="Do anything")]
        fake = Mock()
        fake.call.side_effect = [[window],[window],[window],{"dispatched":True},evidence]
        self.job.hands_free = True
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"):
            result = await Loop(self.router,fake,self.ui).run(self.job,"New chat in Codex",
                       [("keyboard_hotkey",{"keys":["ctrl","n"]})])
        self.assertTrue(result.verified)
        voice = Voice(self.router,self.ui,Mock(),AsyncMock(return_value=result))
        voice.ws = AsyncMock()
        await voice.plan_and_report("one","New chat in Codex",0)
        await voice.plan_and_report("two","Did it work?",0)
        voice.dispatch.assert_awaited_once()
        self.assertIn("verified",voice.ws.send.await_args_list[0].args[0])

    async def test_missing_evidence_never_repeats(self):
        window = dict(self.window,app="Codex",pid=80)
        fake = Mock()
        fake.call.return_value = [window]
        self.job.hands_free = True
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"):
            result = await Loop(self.router,fake,self.ui).run(self.job,"New chat in Codex",
                       [("keyboard_hotkey",{"keys":["ctrl","n"]})])
        self.assertFalse(result.verified)
        self.assertIn("sent",result)
        self.assertEqual(sum(c.args[1]=="keyboard_hotkey" for c in fake.call.call_args_list),1)

    def test_yes_click_rebases_pointer_without_grace_period(self):
        self.guard.movement(4,4)
        self.guard.pointer = lambda:(610,390)
        self.guard.confirm = lambda *_:True
        self.job.ask("Review")
        self.guard.movement(611,390)
        self.job.check()
        self.guard.stop.assert_not_called()
        self.guard.movement(680,390)
        self.guard.stop.assert_called_once_with("Mouse takeover",self.job)
        self.assertTrue(self.job.cancel.is_set())

    def test_stop_during_approval_is_final(self):
        def stop(*args):
            self.guard.abort()
            return True
        self.guard.confirm = stop
        with self.assertRaises(Interrupted):
            self.job.ask("Review")
        self.assertFalse(self.job.confirming)

    def test_confirmed_codex_shortcut_restores_pinned_target(self):
        window = dict(self.window,app="Codex",pid=80)
        self.job.destination = window
        self.desktop.driver = Mock()
        self.guard.movement(30,30)
        self.guard.pointer = lambda:(510,430)
        self.guard.confirm = lambda *_:True
        def simulated_wait(seconds):
            self.guard.movement(511,432)
            self.job.check()
        self.job.wait = simulated_wait
        with patch("mcp_desktop_server.server.perception.tree",side_effect=[[window],[],[window],[window]]), \
             patch("mcp_desktop_server.server.perception.focus") as focus, \
             patch("mcp_desktop_server.server.perception.focus_id",return_value=("9",281)):
            result = self.desktop.call(self.job,"keyboard_hotkey",keys=["ctrl","n"])
        focus.assert_called_once_with("9")
        self.assertTrue(result["dispatched"])
        self.assertFalse(result["verified"])
        self.assertEqual([c.args for c in self.desktop.driver.key.call_args_list],
                         [("ctrl",True),("n",True),("n",False),("ctrl",False)])

    def test_takeover_after_yes_prevents_hotkey(self):
        self.desktop.driver = Mock()
        self.guard.pointer = lambda:(50,50)
        self.guard.confirm = lambda *_:True
        def takeover(seconds):
            self.guard.movement(125,50)
            self.job.check()
        self.job.wait = takeover
        with patch("mcp_desktop_server.server.perception.tree",return_value=[self.window]), \
             patch("mcp_desktop_server.server.perception.focus_id",return_value=("9",281)):
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"keyboard_hotkey",keys=["ctrl","n"])
        self.desktop.driver.key.assert_not_called()
        self.assertIn("Before keyboard hotkey",self.job.phase)

    def test_deny(self):
        with patch("mcp_desktop_server.server.perception.tree",return_value=[self.window]),patch("mcp_desktop_server.server.execute") as run:
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"shell_exec",argv=["never-run"])
            run.assert_not_called()
            self.assertEqual(self.ui.overlay.call_args.args[-1],"warning")

    def test_transport(self):
        conn = Connection(self.desktop)
        init = conn.process(dict(id=1,method="initialize",params={"protocolVersion":"2025-06-18"}))
        self.assertIn("tools",init["result"]["capabilities"])
        conn.process(dict(method="notifications/initialized"))
        tools = conn.process(dict(id=2,method="tools/list"))
        self.assertEqual({t["name"] for t in tools["result"]["tools"]},set(SCHEMAS))
        request = dict(id=3,method="tools/call",params=dict(name="os_get_accessibility_tree",arguments={"active_window_only":True}))
        with patch("mcp_desktop_server.server.perception.tree") as tree:
            self.assertTrue(conn.process(request)["result"]["isError"])
            tree.assert_not_called()

    def test_schema(self):
        for args in [dict(x=True,y=1),dict(x=1,y=1,bad=2),dict(x=0,y=90000)]:
            with self.assertRaises(ValueError):
                validate(args,SCHEMAS["mouse_move"])
        with self.assertRaises(ValueError):
            parse_calls([dict(name="keyboard_type",arguments=json.dumps({"text":"submit\n"}))])

    def test_motion(self):
        pts = list(path((10,20),(800,300),.4))
        self.assertEqual(pts[-1],(800,300))
        self.assertGreater(len(set(pts)),20)

    def test_key_release(self):
        fake = Mock()
        fake.key.side_effect = lambda key,down:self.job.cancel.set() if down else None
        with self.assertRaises(Interrupted):
            perform(fake,self.job,"keyboard_hotkey",dict(keys=["ctrl","a"]),"fast",self.job.check)
        fake.key.assert_called_with("ctrl",False)

    async def test_recovery(self):
        bodies = []
        async def decide(body):
            bodies.append(body)
            if len(bodies)==1:
                return "",[("mouse_click",dict(x=30,y=30,button="left"))]
            return "No observable change",[]
        self.router.decide = decide
        fake = Mock()
        fake.call.return_value = [self.window]
        await Loop(self.router,fake,self.ui).run(self.job,"click")
        self.assertEqual([b["model"] for b in bodies],["fast","fast"])
        self.assertEqual(sum(c.args[1]=="mouse_click" for c in fake.call.call_args_list),1)

    async def test_repeated_stalls_escalate(self):
        from unittest.mock import AsyncMock
        self.router.decide = AsyncMock(side_effect=[
            ("",[("mouse_click",dict(x=x,y=30,button="left"))]) for x in (30,40)
        ]+[("No observable change",[])])
        fake = Mock()
        fake.call.return_value = [self.window]
        await Loop(self.router,fake,self.ui).run(self.job,"click")
        self.assertEqual([c.args[0]["model"] for c in self.router.decide.await_args_list],["fast","fast","deep"])

    async def test_guide(self):
        fake = Mock()
        fake.call.return_value = [self.window]
        with self.assertRaises(ProviderError):
            await Loop(self.router,fake,self.ui).run(self.job,"How do I click?",[("mouse_move",dict(x=5,y=5))])
        self.assertTrue(all(c.args[1]=="os_get_accessibility_tree" for c in fake.call.call_args_list))

    async def test_direct_live_voice_to_mcp_without_http(self):
        from unittest.mock import AsyncMock
        from perch import Control
        control = Control()
        self.addCleanup(control.thread.close)
        control.ui,control.router,control.guard = self.ui,self.router,self.guard
        self.ui.guide_mode.return_value = False
        control.desktop = Mock()
        self.router.decide = AsyncMock(side_effect=AssertionError("unexpected planner POST"))
        active = [dict(self.window,app="Other",pid=17)]
        actions = []
        def call(job,name,**args):
            if name=="os_get_accessibility_tree":
                return active.copy()
            actions.append(name)
            if name=="open_app":
                active[:] = [dict(self.window,app="Writer",pid=18,window="15")]
                return {"registered_name":"Writer","dispatched":True}
            active[0] = dict(active[0],name="New document")
            return {"dispatched":True}
        control.desktop.call.side_effect = call
        sent = []
        async def run(voice):
            async def send(data):
                sent.append(data)
                if data["type"]!="response.create":
                    return
                body = data["response"]
                self.assertEqual(body["conversation"],"none")
                self.assertEqual(body["output_modalities"],["text"])
                names = {t["name"] for t in body["tools"]}
                self.assertIn("keyboard_hotkey",names)
                self.assertFalse({"shell_exec","screen_capture_region","plan_desktop_task"} & names)
                payload = json.loads(body["input"][0]["content"][0]["text"])
                self.assertEqual(len(payload["history"]),len(actions))
                if not actions:
                    part = dict(type="function_call",name="open_app",call_id="a",arguments='{"app_name":"Writer"}')
                elif len(actions)==1:
                    self.assertEqual(payload["observation"]["tree"][0]["app"],"Writer")
                    part = dict(type="function_call",name="keyboard_hotkey",call_id="b",arguments='{"keys":["ctrl","n"]}')
                else:
                    self.assertEqual(payload["observation"]["tree"][0]["name"],"New document")
                    part = dict(type="message",content=[dict(type="output_text",text="New document visible.")])
                response = dict(id="r"+str(len(actions)),metadata=body["metadata"])
                await voice.event(dict(type="response.created",response=response))
                await voice.event(dict(type="response.done",response=dict(response,status="completed",output=[part])))
            voice.send = send
            await voice.event(dict(type="input_audio_buffer.speech_started"))
            await voice.event(dict(type="input_audio_buffer.speech_stopped"))
            await voice.event(dict(type="response.created",response={"id":"voice"}))
            part = dict(type="function_call",name="plan_desktop_task",call_id="goal",
                        arguments='{"goal":"Open Writer and create a new document"}')
            await voice.event(dict(type="response.done",response=dict(id="voice",status="completed",output=[part])))
            await voice.worker
        with patch.object(Voice,"run",run),patch("perch.asyncio.run_coroutine_threadsafe") as schedule, \
             patch("agent_orchestrator.autonomous_loop.asyncio.sleep",new=AsyncMock()):
            control.toggle()
            await schedule.call_args.args[0]
        self.assertEqual(actions,["open_app","keyboard_hotkey"])
        self.assertEqual(len(sent),4)
        self.assertIn("final result unverified",sent[-1]["item"]["output"])
        self.assertIn('"outcome":"unverified"',sent[-1]["item"]["output"])
        self.assertEqual(sent[-1]["item"]["call_id"],"goal")
        self.router.decide.assert_not_awaited()

    async def test_http_planner_keeps_dispatched_button_sequence(self):
        from unittest.mock import AsyncMock
        nodes = self.keypad()
        nodes.append(compact("TextControl","0",(0,90,110,40),9))
        labels = "One Two Five Multiply Four Eight Equals".split()
        displays = ["1","12","125","125 ×","4","48","6,000"]
        activated = []
        def invoke(hwnd,request):
            job,node,pos,check = request
            check(pos)
            activated.append(node["name"])
            nodes[-1] = dict(nodes[-1],name=displays[len(activated)-1])
            return True
        async def decide(body):
            obs = json.loads(body["messages"][-1]["content"][0]["text"])["observation"]
            previous = obs.get("dispatched_inputs",[])
            self.assertEqual([h["target"] for h in previous],activated)
            if len(previous)==7:
                self.assertEqual(obs["tree"][-1]["name"],"6,000")
                return "Display shows 6,000",[]
            node = next(n for n in obs["tree"] if n["name"]==labels[len(previous)])
            return "",[("mouse_click",dict(x=node["cx"],y=node["cy"],button="left"))]
        self.router.decide = decide
        with patch("mcp_desktop_server.server.perception.tree",side_effect=lambda active=True:list(nodes)), \
             patch("mcp_desktop_server.server.perception.still_foreground",return_value=True), \
             patch("mcp_desktop_server.server.perception.hosted_controls",side_effect=invoke), \
             patch("agent_orchestrator.autonomous_loop.asyncio.sleep",new=AsyncMock()):
            result = await Loop(self.router,self.desktop,self.ui).run(self.job,self.job.goal)
        self.assertEqual(result,"Display shows 6,000")
        self.assertEqual(activated,labels)
        self.assertEqual(self.ui.glide.call_count,7)
        self.guard.confirm.assert_not_called()

    async def test_http_repeat_still_blocked(self):
        from unittest.mock import AsyncMock
        click = ("mouse_click",dict(x=30,y=30,button="left"))
        self.router.decide = AsyncMock(return_value=("",[click]))
        fake = Mock()
        fake.call.return_value = [self.window]
        with self.assertRaisesRegex(ProviderError,"Repeated input"):
            await Loop(self.router,fake,self.ui).run(self.job,"click")
        self.assertEqual(sum(c.args[1]=="mouse_click" for c in fake.call.call_args_list),1)

    def test_visual_glide_cancel_and_planning_position(self):
        from overlay_ui.bridge import Bridge
        ui = Bridge()
        ui.control = Mock()
        ui.control.budget_seconds.return_value = ui.control.live_seconds.return_value = 0
        ui.move_pointer = Mock()
        self.job.visual_point = (200,200)
        self.job.wait = Mock()
        ui.glide(self.job,(-230,400),"Aim","balanced")
        ui.aim(self.job,self.window,"Planning")
        ui.drain()
        points = [c.args[0] for c in ui.move_pointer.call_args_list]
        self.assertEqual(points[0],(200,200))
        self.assertEqual(points[-2:],[(-230,400)]*2)
        self.assertGreater(len(set(points)),10)
        def stop(seconds):
            self.job.cancel.set()
            self.job.check()
        self.job.wait = stop
        with self.assertRaises(Interrupted):
            ui.glide(self.job,(500,500),"Aim","fast")
        self.assertEqual(self.job.visual_point,(-230,400))

    async def test_direct_keypad_observe_act_verify(self):
        from unittest.mock import AsyncMock
        nodes = self.keypad()
        nodes.append(compact("TextControl","0",(0,90,110,40),9))
        voice = Voice(self.router,self.ui,self.guard.abort,Mock())
        self.job.realtime_steps = voice.steps
        self.router.decide = AsyncMock(side_effect=AssertionError("extra HTTP request"))
        labels = "One Two Five Multiply Four Eight Equals".split()
        displays = ["1","12","125","125 ×","4","48","6,000"]
        activated = []
        def invoke(hwnd,request):
            job,node,pos,check = request
            check(pos)
            activated.append(node["name"])
            nodes[-1] = dict(nodes[-1],name=displays[len(activated)-1])
            return True
        async def reply(event):
            body = event["response"]
            payload = json.loads(body["input"][0]["content"][0]["text"])
            state = payload["observation"]["tree"]
            self.assertEqual([h["target"] for h in payload["history"]],activated)
            i = len(activated)
            if i<len(labels):
                button = next(n for n in state if n["name"]==labels[i])
                args = dict(x=button["cx"],y=button["cy"],button="left")
                part = dict(type="function_call",name="mouse_click",arguments=json.dumps(args),call_id=f"k{i}")
            else:
                self.assertEqual(state[-1]["name"],"6,000")
                part = dict(type="message",content=[dict(type="output_text",text="Display shows 6,000")])
            r = dict(id=f"d{i}",metadata=body["metadata"])
            await voice.event(dict(type="response.created",response=r))
            await voice.event(dict(type="response.done",response=dict(r,status="completed",output=[part])))
        voice.send = AsyncMock(side_effect=reply)
        with patch("mcp_desktop_server.server.perception.tree",side_effect=lambda active=True:list(nodes)), \
             patch("mcp_desktop_server.server.perception.still_foreground",return_value=True), \
             patch("mcp_desktop_server.server.perception.hosted_controls",side_effect=invoke), \
             patch("agent_orchestrator.autonomous_loop.asyncio.sleep",new=AsyncMock()):
            result = await Loop(self.router,self.desktop,self.ui).run(self.job,self.job.goal)
        self.assertEqual(result,"Display shows 6,000")
        self.assertEqual(activated,labels)
        self.assertEqual(voice.send.await_count,8)
        self.router.decide.assert_not_awaited()
        self.guard.confirm.assert_not_called()

    async def test_complex_voice_preserves_planner(self):
        from unittest.mock import AsyncMock
        from perch import Control
        control = Control()
        self.addCleanup(control.thread.close)
        control.ui,control.router,control.guard = self.ui,self.router,self.guard
        control.desktop = Mock()
        control.desktop.call.return_value = [self.window]
        self.ui.guide_mode.return_value = False
        self.router.decide = AsyncMock(return_value=("Check the code",[]))
        async def run(voice):
            await voice.dispatch("Debug the script",None)
        with patch.object(Voice,"run",run),patch("perch.asyncio.run_coroutine_threadsafe") as schedule:
            control.toggle()
            await schedule.call_args.args[0]
        self.router.decide.assert_awaited_once()
        self.assertEqual(self.router.decide.await_args.args[0]["model"],"deep")

    async def test_direct_live_barge_in_discards_old_decision(self):
        from unittest.mock import AsyncMock
        voice = Voice(self.router,self.ui,self.guard.abort,AsyncMock())
        voice.send = AsyncMock()
        task = asyncio.create_task(voice.steps.decide(self.job,"click",[],{}))
        await asyncio.sleep(0)
        metadata = voice.send.await_args.args[0]["response"]["metadata"]
        response = dict(id="r",metadata=metadata)
        await voice.event(dict(type="response.created",response=response))
        await voice.event(dict(type="input_audio_buffer.speech_started"))
        with self.assertRaises(asyncio.CancelledError):
            await task
        await voice.event(dict(type="response.done",response=dict(response,status="completed",output=[])))
        voice.dispatch.assert_not_awaited()
        self.assertTrue(self.job.cancel.is_set())

    async def test_direct_live_blocks_unsafe_and_partial_calls(self):
        from unittest.mock import AsyncMock
        bad = dict(type="function_call",name="shell_exec",call_id="bad",arguments='{"argv":["anything"]}')
        for status,parts in [("completed",[bad]),("completed",[bad,bad]),("incomplete",[bad]),
                             ("completed",[dict(bad,name="mouse_click")])]:
            voice = Voice(self.router,self.ui,Mock(),Mock())
            async def send(event):
                response = dict(id="r",metadata=event["response"]["metadata"])
                await voice.event(dict(type="response.created",response=response))
                await voice.event(dict(type="response.done",response=dict(response,status=status,output=parts)))
            voice.send = AsyncMock(side_effect=send)
            with self.assertRaises(ProviderError):
                await voice.steps.decide(self.job,"click",[],{})
            voice.send.assert_awaited_once()

    async def test_direct_rejection_no_paid_fallback(self):
        voice = Voice(self.router,self.ui,Mock(),Mock())
        async def send(event):
            await voice.event(dict(type="error",error=dict(event_id=event["event_id"],
                code="unsupported_parameter",message="private")))
        voice.send = send
        self.job.realtime_steps = voice.steps
        desktop = Mock()
        desktop.call.return_value = [self.window]
        self.router.decide = Mock(side_effect=AssertionError("unexpected fallback"))
        with self.assertRaisesRegex(ProviderError,"unsupported_parameter") as caught:
            await Loop(self.router,desktop,self.ui).run(self.job,"click")
        self.assertNotIn("private",str(caught.exception))
        desktop.call.assert_called_once()
        self.router.decide.assert_not_called()

    async def test_voice(self):
        turns = []
        async def record(goal,calls):
            turns.append(calls)
        voice = Voice(self.router,self.ui,self.guard.abort,record)
        from unittest.mock import AsyncMock
        voice.ws = AsyncMock()
        call = dict(type="function_call",name="plan_desktop_task",call_id="x",status="completed",arguments='{"goal":"Move to 10,20"}')
        for rid,status in enumerate(["cancelled","incomplete","completed"],1):
            await voice.event(dict(type="input_audio_buffer.speech_started"))
            await voice.event(dict(type="input_audio_buffer.speech_stopped"))
            await voice.event(dict(type="response.created",response={"id":str(rid)}))
            await voice.event(dict(type="response.output_audio.delta",response_id=str(rid),item_id="a",content_index=0,delta="AQI="))
            evt = dict(type="response.done",response=dict(id=str(rid),status=status,output=[call]))
            await voice.event(evt)
            await voice.event(evt)
        await voice.worker
        self.assertEqual(len(turns),1)
        self.assertTrue(self.job.cancel.is_set())
        await voice.event(dict(type="input_audio_buffer.speech_started"))
        self.assertFalse(voice.sound.pcm)

    async def test_spoken_codex_request(self):
        from unittest.mock import AsyncMock
        goal = "CAN YOU OPEN NEW CHAT ON THE CODEX APP"
        codex = dict(self.window,app="Codex",name="ChatGPT",pid=80)
        other = dict(self.window,app="ChatGPT",name="ChatGPT",pid=81,window="10")
        state = [other]
        actions = []
        def fake_call(job,name,**args):
            if name=="os_get_accessibility_tree":
                return list(state) if args["active_window_only"] else [other,codex]
            actions.append(name)
            if name=="window_focus":
                self.assertEqual(args["window"],codex["window"])
                state[:] = [codex]
            else:
                self.assertEqual(state,[codex])
                self.assertEqual(args["keys"],["ctrl","n"])
            return {"dispatched":True}
        fake = Mock()
        fake.call.side_effect = fake_call
        async def decide(body):
            payload = json.loads(body["messages"][-1]["content"][0]["text"])
            self.assertEqual(payload["request"],goal)
            self.assertEqual(payload["observation"]["requested_window"],codex)
            if not actions:
                return "",[("window_focus",{"window":"9"})]
            if len(actions)==1:
                return "",[("keyboard_hotkey",{"keys":["ctrl","n"]})]
            return "Shortcut sent. Check Codex.",[]
        self.router.decide = decide
        async def dispatch(request,first):
            return await Loop(self.router,fake,self.ui).run(self.job,request,first)
        voice = Voice(self.router,self.ui,Mock(),dispatch)
        voice.ws = AsyncMock()
        self.assertEqual([t["name"] for t in setup()["session"]["tools"]],["plan_desktop_task"])
        call = dict(type="function_call",name="plan_desktop_task",call_id="c",status="completed",
                    arguments=json.dumps({"goal":goal}))
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"):
            await voice.event(dict(type="input_audio_buffer.speech_started"))
            await voice.event(dict(type="input_audio_buffer.speech_stopped"))
            await voice.event(dict(type="response.created",response={"id":"a"}))
            await voice.event(dict(type="response.done",response=dict(id="a",status="completed",output=[call])))
            await voice.worker
        self.assertEqual(actions,["window_focus","keyboard_hotkey"])
        voice.ws.send.assert_awaited_once()
        for kind in ("added","done"):
            await voice.event(dict(type="conversation.item."+kind,item=dict(type="function_call_output",call_id="c")))
        self.assertEqual(voice.ws.send.await_count,2)
        sent = [json.loads(c.args[0]) for c in voice.ws.send.await_args_list]
        self.assertIn("Check Codex",sent[0]["item"]["output"])
        self.assertEqual(sent[1]["response"]["tool_choice"],"none")
        self.ui.mute.assert_not_called()
        await voice.event(dict(type="response.created",response={"id":"b"}))
        with self.assertRaises(ProviderError):
            await voice.event(dict(type="response.done",response=dict(id="b",status="completed",output=[dict(call,call_id="repeat")])))

    async def test_wrong_app_blocks_shortcut(self):
        self.job.destination = dict(self.window,app="Codex",pid=80)
        other = dict(self.window,app="ChatGPT",pid=81)
        with patch("mcp_desktop_server.server.perception.tree",return_value=[other]):
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"keyboard_hotkey",keys=["ctrl","n"])
        self.assertIsNone(self.desktop.driver)

    async def test_missing_codex_never_guesses(self):
        fake = Mock()
        fake.call.return_value = [dict(self.window,name="Codex",app="ChatGPT")]
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"):
            with self.assertRaisesRegex(ProviderError,"No matching"):
                await Loop(self.router,fake,self.ui).run(self.job,"New chat in Codex")
        self.assertEqual(fake.call.call_count,1)

    def test_codex_product_identity(self):
        from mcp_desktop_server.perception import windows_app_name
        def metadata(path,key):
            if key.endswith("Translation"):
                return [(1033,1200)]
            return "Codex" if key.endswith("ProductName") else "OpenAI OpCo, LLC"
        self.assertEqual(windows_app_name("ChatGPT.exe",metadata),"Codex")
        self.assertEqual(windows_app_name("Other.exe",metadata),"Other")
        self.assertEqual(windows_app_name("ChatGPT.exe",lambda p,k: []),"ChatGPT")
        for field in ("ProductName","CompanyName"):
            def mismatch(path,key):
                return "Other" if key.endswith(field) else metadata(path,key)
            self.assertEqual(windows_app_name("ChatGPT.exe",mismatch),"ChatGPT")

    async def test_error_stays_local_without_spoken_retry(self):
        from unittest.mock import AsyncMock
        async def stopped(goal,first):
            self.ui.status("No matching app window")
        voice = Voice(self.router,self.ui,Mock(),stopped)
        voice.ws = AsyncMock()
        await voice.plan_and_report("call","New chat in Codex",0)
        self.ui.status.assert_called_with("No matching app window")
        voice.ws.send.assert_awaited_once()
        payload = json.loads(voice.ws.send.await_args.args[0])
        self.assertEqual(payload["type"],"conversation.item.create")
        self.assertNotIn("No matching",payload["item"]["output"])
        self.assertFalse(voice.eligible)

    async def test_duplicate_codex_windows_blocked(self):
        fake = Mock()
        fake.call.return_value = [dict(self.window,app="Codex",window=str(i)) for i in (1,2)]
        with patch("agent_orchestrator.autonomous_loop.sys.platform","win32"):
            with self.assertRaisesRegex(ProviderError,"Multiple app"):
                await Loop(self.router,fake,self.ui).run(self.job,"New chat in Codex")
        fake.call.assert_called_once()

    async def test_order(self):
        voice = Voice(self.router,self.ui,Mock(),Mock())
        with self.assertRaises(ProviderError):
            await voice.event(dict(type="response.created",response={"id":"rogue"}))


    def test_approved_focus_drift(self):
        self.guard.confirm = lambda *_:True
        self.desktop.driver = Mock()
        with patch("mcp_desktop_server.server.perception.tree",return_value=[self.window]), \
             patch("mcp_desktop_server.server.perception.focus_id",side_effect=[("9",22),("9",23)]):
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"keyboard_type",text="Hello")
            self.desktop.driver.char.assert_not_called()

    def test_release_drag(self):
        fake = Mock()
        fake.position.side_effect = [(0,0),(10,10),(10,10)]
        fake.button.side_effect = lambda key,down:self.job.cancel.set() if down else None
        with self.assertRaises(Interrupted):
            perform(fake,self.job,"mouse_drag",dict(x=10,y=10,to_x=80,to_y=80),"fast",self.job.check)
        fake.button.assert_called_with("left",False)

    def test_stale_job(self):
        self.guard.begin()
        with self.assertRaises(Interrupted):
            self.desktop.call(self.job,"mouse_move",x=4,y=5)

    def click_fixture(self,activate):
        window = dict(self.window,win32=True,pid=13,app="Sample")
        field = compact("ButtonControl","Next page",(25,25,50,50),9)
        self.job.hands_free = True
        self.job.wait = lambda seconds:self.job.check()
        self.desktop.driver = Mock()
        with patch("mcp_desktop_server.server.perception.tree",return_value=[window,field]), \
             patch("mcp_desktop_server.server.perception.still_foreground",return_value=True), \
             patch("mcp_desktop_server.server.perception.hosted_controls",side_effect=activate), \
             patch("mcp_desktop_server.server.perform") as physical:
            self.physical = physical
            return self.desktop.call(self.job,"mouse_click",x=50,y=50,button="left")

    def test_accessible_activation_no_mouse(self):
        def activate(hwnd,request):
            job,node,point,verify = request
            verify(point)
            return True
        result = self.click_fixture(activate)
        self.assertEqual(result["method"],"accessibility")
        self.physical.assert_not_called()
        self.ui.pointer.assert_called_with(self.job,(50,50),"Activate")

    def test_human_mode_default_and_physical_button(self):
        with patch("mcp_desktop_server.server.sys.platform","win32"):
            self.desktop = Desktop(self.ui,self.guard)
        self.assertTrue(self.desktop.human_mode)
        self.click_fixture(AssertionError("unexpected direct activation"))
        self.physical.assert_called_once()
        self.assertEqual(self.physical.call_args.args[2],"mouse_click")
        self.assertTrue(self.job.human_mode)

    def test_human_mode_blocks_shell_and_guide_input(self):
        self.desktop.human_mode = True
        with patch("mcp_desktop_server.server.execute") as execute:
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"shell_exec",argv=["example"])
            execute.assert_not_called()
        self.job.guide = True
        with patch("mcp_desktop_server.server.open_app") as launch:
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"open_app",app_name="Editor")
            launch.assert_not_called()

    def test_search_nested_labels(self):
        from mcp_desktop_server.human import result_button
        from mcp_desktop_server.perception import decode_search
        for role,title,parts in [
                ("ListItem","",["Best match","Photo Studio","App"]),
                ("Group","Photo Studio",["Desktop app"]),
                ("Custom","Photo Studio, App, Press right to switch preview",[]),
                ("Button","Photo Studio",["Photo Studio","Microsoft Store app"])]:
            rows = decode_search([[role,title,10,20,140,60,parts]],42)
            self.assertEqual(result_button(rows,"Photo Studio")["cx"],80)

    def test_search_separate_suggestions_are_never_merged(self):
        from mcp_desktop_server.human import result_button
        from mcp_desktop_server.perception import decode_search
        rows = decode_search([["ListItem","Writer",10,20,100,30,["Web"]],
                              ["ListItem","Other",10,50,100,30,["App"]],
                              ["Button","",10,80,100,30,["Writer","App","Uninstall"]]],42)
        self.assertIsNone(result_button(rows,"Writer"))

    @patch("mcp_desktop_server.search_ocr.visible_match",return_value=None)
    def test_search_read_failure_stays_in_search(self,ocr):
        from mcp_desktop_server.human import Human
        self.job.launch_origin = 9
        self.job.wait = lambda _:self.job.check()
        self.desktop.driver = Mock()
        shell = Human(self.desktop,self.job)
        shell.start_search = Mock(return_value=((81,42),self.job.check))
        gui = Mock()
        gui.GetForegroundWindow.return_value = 9
        with patch.dict("sys.modules",{"win32gui":gui}), patch(
                "mcp_desktop_server.human.perception.hosted_controls",side_effect=RuntimeError()), patch(
                "mcp_desktop_server.human.os.startfile",create=True) as launch:
            with self.assertRaises(Interrupted):
                shell.launch("Writer","id")
            launch.assert_not_called()
        self.assertIn("accessibility read failed",self.job.stop_reason)
        self.desktop.driver.key.assert_not_called()
        self.desktop.driver.button.assert_not_called()

    def test_number_readout_evidence(self):
        from agent_orchestrator.autonomous_loop import visible_result
        def screen(label):
            return [self.window, compact("TextControl",label,(0,0,40,30),9)]
        for answer in ("6000","VISIBLE: 6,000"):
            self.assertTrue(visible_result(answer,screen("0"),screen("Display is 6,000")).verified)
            self.assertFalse(visible_result(answer,screen("6000"),screen("Display is 6,000")).verified)
            for unrelated in ("6,000 results","Display is 60,000","6,00","6000 + 1"):
                self.assertFalse(visible_result(answer,screen("0"),screen(unrelated)).verified)

    def test_search_layouts(self):
        from mcp_desktop_server.human import result_button
        for name in ("Best match, Photo Lab, App","Photo Lab – Desktop app","App: Photo Lab",
                     "Photo Lab, Trusted Microsoft Store app","Photo Lab · System app"):
            row = compact("DataItemControl",name,(0,0,90,30),9)
            self.assertEqual(result_button([row],"Photo Lab"),row)
        for name in ("Photo Lab","Photo Lab, Web","Photo Lab App installer","Photo Lab, App, Run as administrator"):
            self.assertIsNone(result_button([dict(row,name=name)],"Photo Lab"))

    def test_delayed_search_revalidates_before_click(self):
        from mcp_desktop_server.human import Human
        self.job.launch_origin = 9
        self.job.wait = lambda _:self.job.check()
        self.desktop.driver = Mock()
        shell = Human(self.desktop,self.job)
        shell.start_search = Mock(return_value=((81,42),Mock()))
        shell.click = Mock(side_effect=lambda p,l,c,v:v())
        row = compact("ListItemControl","Best match, Studio, App",(30,60,100,40),81)
        gui = Mock()
        gui.GetForegroundWindow.return_value = 9
        gui.WindowFromPoint.return_value = 81
        with patch.dict("sys.modules",{"win32gui":gui}), patch(
                "mcp_desktop_server.human.perception.hosted_controls",
                side_effect=[[],[row],[row],[row],[dict(row,cx=120)]]):
            shell.launch("Studio","id")
            self.assertEqual(shell.click.call_args.args[0],(80,80))
            with self.assertRaises(Interrupted):
                shell.launch("Studio","id")

    def test_result_evidence(self):
        from agent_orchestrator.autonomous_loop import visible_result
        old = [self.window, compact("TextControl","0",(0,0,30,30),9)]
        new = [self.window,dict(old[1],name="6,000")]
        self.assertTrue(visible_result("VISIBLE: 6,000",old,new).verified)
        for answer in ("Done","VISIBLE: 0","VISIBLE: 7000","Not VISIBLE: 6,000"):
            self.assertFalse(visible_result(answer,old,new).verified)
        self.assertFalse(visible_result("VISIBLE: 6,000",new,new).verified)
        self.assertFalse(visible_result("VISIBLE: 6,000",old,[self.window,dict(new[1],role="ButtonControl")]).verified)

    async def test_truncation_diagnostic(self):
        self.streaming([self.piece({"content":"partial"},"length"),"[DONE]"])
        with self.assertRaisesRegex(ProviderError,"output limit"):
            await self.router.decide(self.router.body("navigate",[],{}))
        self.assertEqual(len(self.sent_plans),1)

    def test_focus_switched_during_hit_test(self):
        from mcp_desktop_server import perception
        gui = Mock()
        gui.GetForegroundWindow.side_effect = [9,12]
        gui.WindowFromPoint.return_value = 9
        with patch.dict("sys.modules",{"win32gui":gui}), patch.object(perception,"window_owner",return_value=4):
            self.assertFalse(perception.still_foreground(dict(self.window,pid=4),(50,50)))

    async def test_reviewed_visual_fallback_once(self):
        self.job.human_mode = True
        self.guard.confirm = Mock(return_value=True)
        img = Crops().encode(Image.new("RGB",(40,40)),(5,5),1)
        sent = []
        async def decide(body):
            sent.append(body)
            if len(sent)==1:
                return "",[("screen_capture_region",dict(x=5,y=5,w=40,h=40,scale=1))]
            return "A dark square",[]
        self.router.decide = decide
        with patch("mcp_desktop_server.server.perception.tree",return_value=[self.window]), patch(
                "mcp_desktop_server.server.perception.Crops.capture",return_value=img.copy()):
            await Loop(self.router,self.desktop,self.ui).run(self.job,"Describe the canvas")
        self.guard.confirm.assert_called_once()
        self.assertEqual([b["model"] for b in sent],["fast","deep"])
        self.assertNotIn(img["jpeg"],str(sent[0]))
        self.assertIn(img["jpeg"],str(sent[1]))

    def test_hands_free_no_visual_capture(self):
        self.job.hands_free = True
        with patch("mcp_desktop_server.server.perception.tree",return_value=[self.window]), patch(
                "mcp_desktop_server.server.perception.Crops.capture") as capture:
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"screen_capture_region",x=0,y=0,w=200,h=200,scale=1)
            capture.assert_not_called()

    def test_covered_reviewed_crop_discarded(self):
        nodes = [dict(self.window,win32=True)]
        self.guard.confirm = Mock(return_value=True)
        with patch("mcp_desktop_server.server.perception.tree",return_value=nodes), patch(
                "mcp_desktop_server.server.perception.still_foreground",side_effect=[True]*9+[False]), patch(
                "mcp_desktop_server.server.perception.Crops.capture",return_value={"jpeg":"fake"}) as capture:
            with self.assertRaises(Interrupted):
                self.desktop.call(self.job,"screen_capture_region",x=0,y=0,w=200,h=200,scale=1)
            capture.assert_called_once()
            self.guard.confirm.assert_called_once()

    def test_human_search_results_require_app_category(self):
        from mcp_desktop_server.human import result_button
        target = compact("ListItemControl","Writer, App",(10,5,50,40),7)
        other = dict(target,name="Writer, Web")
        self.assertEqual(result_button([target,other],"Writer"),target)
        self.assertIsNone(result_button([other],"Writer"))
        self.assertIsNone(result_button([target],"Write"))
        with self.assertRaises(Interrupted):
            result_button([target,target],"Writer")

    def test_pointer_summary_samples_real_positions(self):
        driver = Mock()
        driver.position.return_value = (0,0)
        def move(point):
            driver.position.return_value = point
        driver.move.side_effect = move
        self.job.wait = lambda _:self.job.check()
        perform(driver,self.job,"mouse_click",dict(x=420,y=240),"balanced",self.job.check,Mock())
        self.assertEqual(self.job.motion_paths,1)
        self.assertGreater(self.job.motion_samples,10)
        self.assertEqual(self.job.click_count,1)

    @patch("mcp_desktop_server.search_ocr.visible_match",return_value=None)
    def test_human_missing_result_never_blindly_presses_enter(self,ocr):
        from mcp_desktop_server.human import Human
        self.job.launch_origin = 9
        self.job.wait = lambda _:self.job.check()
        self.desktop.driver = Mock()
        shell = Human(self.desktop,self.job)
        shell.start_search = Mock(return_value=((23,5),self.job.check))
        gui = Mock()
        gui.GetForegroundWindow.return_value = 9
        with patch.dict("sys.modules",{"win32gui":gui}), \
             patch("mcp_desktop_server.human.perception.hosted_controls",return_value=[]):
            with self.assertRaises(Interrupted):
                shell.launch("Writer","registered")
        self.assertIn("Search left open",self.job.stop_reason)
        self.desktop.driver.key.assert_not_called()
        self.desktop.driver.button.assert_not_called()

    def test_human_focus_change_never_clicks(self):
        from mcp_desktop_server.human import Human
        self.desktop.driver = Mock()
        self.desktop.driver.position.return_value = (0,0)
        self.job.wait = lambda _:self.job.check()
        shell = Human(self.desktop,self.job)
        gui = Mock()
        gui.GetForegroundWindow.side_effect = [4,4,4,5]
        with patch.dict("sys.modules",{"win32gui":gui}), \
             patch("mcp_desktop_server.human.perception.window_owner",return_value=8), \
             patch("mcp_desktop_server.human.caption_point",return_value=(140,40)), \
             patch("mcp_desktop_server.human.ready"):
            with self.assertRaises(Interrupted):
                shell.focus(dict(window="9",pid=8,app="Viewer"))
        self.desktop.driver.button.assert_not_called()

    def test_human_launch_never_replays_directly(self):
        from mcp_desktop_server.actuation import open_app
        self.job.hands_free = True
        self.job.goal = "Open Editor"
        self.job.wait = lambda _:self.job.check()
        entry = Mock(Name="Editor",Path="suite!editor")
        entry.ExtendedProperty.side_effect = lambda field:"suite!editor" if field.endswith(".ID") else None
        client = Mock()
        folder = client.Dispatch.return_value.NameSpace.return_value
        folder.Items.return_value = [entry]
        folder.ParseName.return_value = entry
        human = Mock()
        human.launch.side_effect = Interrupted()
        with patch.dict("sys.modules",{"pythoncom":Mock(),"win32gui":Mock(),"win32com.client":client}):
            with self.assertRaises(Interrupted):
                open_app("Editor",self.job,self.ui.status,human)
        human.launch.assert_called_once_with("Editor","suite!editor")
        entry.InvokeVerb.assert_not_called()

    def test_unsupported_button_shared_mouse_once(self):
        self.click_fixture(lambda *args:False)
        self.physical.assert_called_once()

    def test_uncertain_invocation_never_falls_back(self):
        with self.assertRaises(Interrupted):
            self.click_fixture(Interrupted())
        self.physical.assert_not_called()

    def test_cancel_before_direct_invocation(self):
        def cancel(hwnd,request):
            job,node,point,verify = request
            job.cancel.set()
            job.check()
        with self.assertRaises(Interrupted):
            self.click_fixture(cancel)
        self.physical.assert_not_called()

    async def test_crop_failure_reports_current_tool(self):
        self.job.phase = "window focus dispatched"
        fake = Mock()
        fake.call.side_effect = ValueError("Use labelled controls")
        with self.assertRaisesRegex(ProviderError,"screen capture region .* No image sent"):
            await Loop(self.router,fake,self.ui).tool(self.job,"screen_capture_region",{})
        self.assertNotIn("focus",self.job.phase)

    async def test_planning_cursor_without_physical_input(self):
        from unittest.mock import AsyncMock
        self.router.decide = AsyncMock(return_value=("done",[]))
        desktop = Mock()
        desktop.call.return_value = [self.window]
        await Loop(self.router,desktop,self.ui).run(self.job,"look")
        self.ui.aim.assert_called_with(self.job,self.window,"Planning")
        desktop.call.assert_called_once_with(self.job,"os_get_accessibility_tree",active_window_only=True)

    def test_labelled_crop_denied(self):
        field = compact("button","Save",(25,25,50,50),9)
        with patch("mcp_desktop_server.server.perception.tree",return_value=[self.window,field]), \
             patch("mcp_desktop_server.server.perception.Crops.capture") as capture:
            with self.assertRaises(ValueError):
                self.desktop.call(self.job,"screen_capture_region",x=0,y=0,w=200,h=200,scale=1)
            capture.assert_not_called()

    async def test_stale_observation(self):
        fake = Mock()
        fake.call.side_effect = [[self.window],[]]
        with self.assertRaises(Interrupted):
            await Loop(self.router,fake,self.ui).run(self.job,"move",[("mouse_move",dict(x=15,y=15))])
        self.assertTrue(all(c.args[1]=="os_get_accessibility_tree" for c in fake.call.call_args_list))


    async def test_gpt_live_delegation(self):
        self.router.voice = "openai/gpt-live-1.2"
        opening = setup(self.router.voice)
        self.assertEqual(opening["type"],"session.start")
        self.assertNotIn("tools",opening["session"])
        self.assertEqual(opening["session"]["instructions"],MASTER_MCP_SYSTEM_PROMPT)
        results = []
        async def plan(goal,first):
            results.append((goal,first))
        v = Voice(self.router,self.ui,self.guard.abort,plan)
        for i,word in enumerate(["Open"," Notepad"]):
            await v.event(dict(type="session.input_transcript.delta",delta=word,start_ms=i*500,end_ms=(i+1)*500))
        self.assertFalse(results)
        await v.event(dict(type="session.delegation.created",offset_ms=1200,delegation=dict(id="task1",target="client")))
        await v.worker
        self.assertEqual(results,[("Open Notepad",None)])
        await v.event(dict(type="session.delegation.created",offset_ms=1400,delegation=dict(id="task2",target="client")))
        self.assertEqual(len(results),1)

    async def test_gpt_live_interruption(self):
        self.router.voice = "openai/gpt-live-1.2"
        handler = Mock()
        v = Voice(self.router,self.ui,self.guard.abort,handler)
        await v.event(dict(type="session.input_transcript.delta",delta="Open",start_ms=0,end_ms=100))
        await v.event(dict(type="session.delegation.created",offset_ms=200,delegation=dict(id="task",target="client")))
        await v.event(dict(type="session.output_audio.delta",delta="AQI="))
        self.assertEqual(len(v.sound.pcm),2)
        await v.event(dict(type="session.input_transcript.delta",delta="stop",start_ms=400,end_ms=600))
        with self.assertRaises(asyncio.CancelledError):
            await v.worker
        self.assertFalse(v.sound.pcm)
        handler.assert_not_called()


    def test_stdio_protocol(self):
        import io
        from mcp_desktop_server.transport import serve
        messages = [
            dict(jsonrpc="2.0",id=1,method="initialize",params=dict(protocolVersion="2024-11-05")),
            dict(jsonrpc="2.0",method="notifications/initialized"),
            dict(jsonrpc="2.0",id=2,method="tools/list"),
            dict(jsonrpc="2.0",id=3,method="ping")
        ]
        out = io.StringIO()
        with patch("sys.stdin",io.StringIO("\n".join(map(json.dumps,messages)))),patch("sys.stdout",out):
            serve("stdio",self.desktop)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([packet["id"] for packet in replies],[1,2,3])
        self.assertEqual(len(replies[1]["result"]["tools"]),len(SCHEMAS))
