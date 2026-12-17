"""Regression checks for input routing, permissions, persisted timelines and subtitle export.
Run with the installed LiveTrans Python; no credentials or network required.
"""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from types import SimpleNamespace
import queue
import threading
import json
import re
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import audio_input as audio
import session
import host

class OnlineTests(unittest.TestCase):
    def test_system_version_boundary(self):
        for version,expected in [('13.6',False),('14.0',False),('14.3.9',False),('14.4',True),('14.4.1',True),('15',True),('27.2.1',True),('invalid',False)]:
            self.assertEqual(audio.supported(version),expected,version)
        with patch.object(audio,'supported',return_value=False):
            audio.validate('microphone')
            for mode in ('system','app'):
                with self.assertRaisesRegex(ValueError,'audio_requires_macos'):audio.validate(mode,'com.apple.Safari')

    def test_permission_fail_closed(self):
        for status in ('denied','unknown','unavailable'):
            with patch.object(audio,'supported',return_value=True), patch.object(audio,'audio_status',return_value={'permission':status}):
                with self.assertRaises(ValueError):audio.validate('system')
                audio.validate('microphone')
        with patch.object(audio,'audio_status',return_value={'permission':'granted'}):
            audio.validate('app','com.apple.Safari')
            for bad in ('','--system','local.livetrans.launcher'):
                with self.assertRaises(ValueError):audio.validate('app',bad)

    def test_srt_formats_discard_failure_and_resume(self):
        events=[{'type':'session','audio_source':'system'},
            {'type':'final','id':'one:a','offset':1.2345,'timeline':1.2345,'end':3.5,'en':'Old'},
            {'type':'en','id':'one:a','offset':1.2345,'timeline':1.2345,'end':3.5,'en':'Hello 日本語'},
            {'type':'translation','id':'one:a','translation':'你好'},
            {'type':'en','id':'one:b','offset':5,'timeline':5,'en':'Discard'},
            {'type':'discard','id':'one:b'},
            {'type':'en','id':'one:c','offset':61,'timeline':61,'en':'Missing'},
            {'type':'translation','id':'one:c','translation':session.FAILED},
            {'type':'en','id':'two:a','offset':0.5,'timeline':70.5,'en':'Resumed'},
            {'type':'translation','id':'two:a','translation':'继续'}]
        for mode,n in [('original',3),('translation',2),('bilingual',3)]:
            text=audio.srt_text(events,mode);chunks=text.strip().split('\n\n')
            self.assertEqual(len(chunks),n)
            self.assertNotIn('Old',text);self.assertNotIn('Discard',text);self.assertNotIn(session.FAILED,text)
            self.assertIn('00:00:01,234 --> 00:00:03,500',text)
            self.assertIn('00:01:10,500',text)
            self.assertEqual(text.encode().decode(),text)
            for i,chunk in enumerate(chunks,1):
                lines=chunk.splitlines();self.assertEqual(int(lines[0]),i)
                self.assertRegex(lines[1],r'^\d{2,}:\d{2}:\d{2},\d{3} --> \d{2,}:\d{2}:\d{2},\d{3}$')
            if mode=='translation':self.assertNotIn('Hello',text)
            if mode=='original':self.assertNotIn('你好',text)
        self.assertEqual(audio.srt_text([], 'original'),'')
        with self.assertRaises(ValueError):audio.srt_text(events,'bad')
        # Pre-v0.3.0 records have offsets but no explicit timeline: resumed run must follow old run.
        legacy=[{'type':'en','id':'old:1','offset':40,'en':'First'}, {'type':'en','id':'new:1','offset':2,'en':'Second'}]
        self.assertIn('00:00:45,000',audio.srt_text(legacy))
        long=[{'type':'en','id':'long:1','offset':3600.9999,'en':'Hour'}]
        self.assertIn('01:00:01,000',audio.srt_text(long))

    def test_journal_run_metadata_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);now=datetime.now().astimezone()
            a=session.Journal(folder,'QA','test',now,audio_source='system')
            a.sentence('en',1,'Sentence',end=2.5);a.translated(1,'Sentence','句子')
            md=a.path;a.close()
            b=session.Journal(folder,'QA','test',now,resume=md,audio_source='microphone')
            b.sentence('en',0,'Again',end=1);b.translated(0,'Again','再次');b.close()
            events=session.read_events(md.with_suffix('.jsonl'))
            starts=[e['timeline'] for e in events if e['type']=='en']
            self.assertGreater(starts[1],starts[0])
            self.assertEqual({e['mode'] for e in events if e['type']=='audio_source'},{'online','onsite'})
            h=host.Host(folder)
            with patch.object(h,'archive_dir',return_value=folder):
                first=Path(h.export_srt(md.name,'bilingual')['path']);data=first.read_bytes()
                second=Path(h.export_srt(md.name,'bilingual')['path'])
                self.assertNotEqual(first,second);self.assertEqual(first.read_bytes(),data)
                self.assertEqual(h.describe(md)['audio_source'],'mixed')
                with self.assertRaises(ValueError):h.export_srt('../outside.md','bilingual')

    def test_seven_language_catalog(self):
        from i18n import CATALOG
        self.assertEqual(len(CATALOG['languages']), 7)
        english=CATALOG['strings']['en']
        for lang,strings in CATALOG['strings'].items():
            self.assertEqual(set(strings),set(english),lang)
            for key,value in strings.items():
                self.assertEqual(set(re.findall(r'{(\w+)}',value)),set(re.findall(r'{(\w+)}',english[key])),(lang,key))
        self.assertIn('audio_permission_guide',english)

    def test_online_pause_preserves_clock_without_recording_room(self):
        import numpy as np
        state=session.SessionState('Pause','zh-Hans',save_preferences=False)
        raw=queue.SimpleQueue();reset=object()
        gate=session.AudioGate(raw,state,reset,keep_clock=True)
        state.paused=True;gate.put(np.ones(320,dtype=np.float32))
        self.assertIs(raw.get(),reset);self.assertEqual(float(raw.get().sum()),0)
        state.paused=False;gate.put(np.ones(320,dtype=np.float32))
        self.assertEqual(float(raw.get().sum()),320)
        old=queue.SimpleQueue();gate=session.AudioGate(old,state,reset)
        state.paused=True;gate.put(np.ones(320,dtype=np.float32))
        self.assertIs(old.get(),reset);self.assertTrue(old.empty())

    def test_bridge_pcm_and_child_shutdown(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);script=folder/'helper'
            body=('import sys,json,struct,time\n'
                'if "--status" in sys.argv: print(json.dumps({"permission":"granted","supported":True}));sys.exit()\n'
                'sys.stderr.write(json.dumps({"event":"notice","key":"audio_connected"})+"\\n");sys.stderr.flush()\n'
                'sys.stdout.buffer.write(struct.pack("<f",0.25)*320*4);sys.stdout.buffer.flush();time.sleep(10)\n')
            import shlex
            script.write_text('#!/bin/sh\nexec '+shlex.quote(sys.executable)+' -c '+shlex.quote(body)+' "$@"\n')
            script.chmod(0o700)
            args=SimpleNamespace(audio_source='system',audio_app='',stop=threading.Event())
            received=[]
            class Sink:
                def put(self,block):
                    received.append(block)
                    if len(received)>=3:args.stop.set()
            journal=session.Journal(folder,'Bridge','test',datetime.now().astimezone())
            with patch.dict(os.environ,{'LIVETRANS_AUDIO_HELPER':str(script)}):audio.system_audio_source(args,Sink(),journal,lambda event:None)
            self.assertEqual(len(received),3);self.assertEqual(str(received[0].dtype),'float32')
            self.assertEqual(len(received[0]),320);self.assertEqual(float(received[0][0]),.25)
            journal.close()

    def test_microphone_callback_and_reconnect(self):
        import numpy as np
        frames=queue.SimpleQueue();args=SimpleNamespace(device=None,stop=threading.Event(),audio_stats={'overflow':0})
        class SD:
            count=0
            def _terminate(self):pass
            def _initialize(self):pass
            def query_devices(self,selected,kind):return {'name':'Test microphone'}
            def InputStream(owner,**kwargs):
                self.assertEqual(kwargs['samplerate'],16000);self.assertEqual(kwargs['channels'],1)
                class Stream:
                    active=False
                    def __enter__(self):
                        owner.count+=1;kwargs['callback'](np.ones((480,1),dtype=np.float32),480,None,False)
                        if owner.count==2:args.stop.set()
                        return self
                    def __exit__(self,*_):pass
                return Stream()
        with tempfile.TemporaryDirectory() as folder:
            a=session.Journal(folder,'Mic','test',datetime.now().astimezone())
            notices=[]
            with patch.object(session,'default_input_id',return_value=1):session.microphone_source(SD(),args,frames,a,notices.append)
            self.assertEqual([n['key'] for n in notices],['mic_disconnected','mic_reconnected'])
            self.assertEqual(len(frames.get()),480);self.assertEqual(len(frames.get()),480)
            a.close()

if __name__=='__main__':unittest.main(verbosity=2)
