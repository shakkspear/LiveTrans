"""Run the guest polling loop and clock offline with a synthetic browser timer."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

SRC = Path(__file__).resolve().parents[1] / "src"


@unittest.skipUnless(shutil.which("node"), "node not installed")
class GuestPoll(unittest.TestCase):
    def replay(self, mode):
        js = (SRC / "classroom.js").read_text()
        source = js[js.index("function renderClock("):js.index("function renderReceipt(")]
        source += js[js.index("let since=0"):js.index("function connect(")]
        probe = """
const mode=process.argv[1], P='/s/fixture', localHost=false, t=key=>key;
let connection='', currentState={started_at:1}, receipt=null, instantUntil=0;
let now=5000, scheduled=null, calls=0, online=false;
Date.now=()=>now;
const dot={classList:{add(){online=true},remove(){online=false}}},elapsed={},st={},live={textContent:''};
function $(id){return {dot,elapsed,st,live}[id]}
function setTimeout(fn,ms){if(fn===poll)scheduled=ms}
function clearTimeout(){}
function applyAppearance(){}
function setDisplayStyle(){}
function handle(m){
  if(m.type==='state'){currentState=m;renderClock()}
  if(m.type==='end')receipt=m;
}
async function fetch(){
  calls++;
  const msgs=[];
  if(calls>1){
    if(mode==='temporary'&&calls<4||mode==='offline')throw Error('fixture');
    if(mode==='expired'||mode==='missing'||mode==='outage')
      return {ok:false,status:mode==='outage'?502:404,json(){
        if(mode==='missing')throw Error('plain text');return {error_key:'unknown_action'}
      }};
    if(mode==='ended')msgs.push({type:'state',started_at:1,ended_at:6,ended:true});
    if(mode==='receipt')msgs.push({type:'end'});
  }
  return {ok:true,status:200,json:()=>({msgs,partial:'',next:calls})};
}
(async()=>{
  renderClock();
  for(let i=0;i<160;i++){
    scheduled=null;
    await poll();
    if(scheduled===null)break;
    now+=scheduled;renderClock();
  }
  const last=elapsed.textContent;
  now+=30000;renderClock();
  console.log(JSON.stringify({calls,online,scheduled,st:st.textContent,ended:!!currentState.ended,
    last,frozen:last===elapsed.textContent}));
})()
"""
        p = subprocess.run(["node", "-e", source + probe, mode], check=True, text=True,
                           capture_output=True, timeout=10)
        return json.loads(p.stdout)

    def test_expired_link_stops_even_for_plain_text_404(self):
        for mode in ("expired", "missing"):
            with self.subTest(mode=mode):
                result = self.replay(mode)
                self.assertEqual(result["calls"], 2)
                self.assertTrue(result["frozen"])
                self.assertFalse(result["online"])
                self.assertEqual(result["st"], "share_link_unavailable")

    def test_class_end_or_receipt_stops_guest_polling(self):
        for mode in ("ended", "receipt"):
            with self.subTest(mode=mode):
                result = self.replay(mode)
                self.assertEqual(result["calls"], 2)
                self.assertTrue(result["frozen"])
                self.assertEqual(result["st"], "ended")

    def test_transient_failure_recovers(self):
        result = self.replay("temporary")
        self.assertEqual(result["calls"], 160)
        self.assertEqual(result["scheduled"], 700)
        self.assertTrue(result["online"])
        self.assertFalse(result["ended"] or result["frozen"])
        self.assertEqual(result["st"], "")

    def test_prolonged_failure_stops_without_claiming_class_ended(self):
        for mode in ("offline", "outage"):
            with self.subTest(mode=mode):
                result = self.replay(mode)
                self.assertGreater(result["calls"], 3)
                self.assertLess(result["calls"], 20)
                self.assertTrue(result["frozen"])
                self.assertFalse(result["online"] or result["ended"])
                self.assertEqual(result["st"], "share_link_unavailable")
