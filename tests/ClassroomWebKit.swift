import AppKit
import WebKit

@main struct ClassroomWebKit {
    @MainActor static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let owner = AppDelegate()
        owner.toolbar.owner = owner
        owner.buildWindow()
        let args = CommandLine.arguments
        owner.hostURL = URL(string: args[1])
        let classroom = URL(string: args[2])!
        Task { @MainActor in
            var failures = 0
            func check(_ name: String, _ value: Bool) {
                print("\(name)=\(value)")
                if !value { failures += 1 }
            }
            func wait(_ js: String) async -> Bool { await owner.waitFor(js, seconds: 6) }
            owner.web.load(URLRequest(url: classroom))
            let native = "document.body.classList.contains('native-toolbar')"
            check("native", await wait(native))
            switch args[3] {
            case "bridge":
                owner.status.owner = owner
                owner.refreshNativeStatus()
                for _ in 0..<60 where owner.status.classroom == nil { try? await Task.sleep(for: .milliseconds(50)) }
                @MainActor func menuItem() -> NSStatusItem? {
                    Mirror(reflecting: owner.status).children.first { $0.label == "item" }?.value as? NSStatusItem
                }
                let liveItem = menuItem()
                check("singleLiveMenu", liveItem != nil && liveItem?.button?.title.contains("●") == true)
                _ = await owner.js("return await control('set_font',{overlay_font:32})")
                owner.refreshNativeStatus()
                for _ in 0..<60 where owner.status.classroom?.overlayFont != 32 {
                    try? await Task.sleep(for: .milliseconds(50))
                }
                check("menuFont", owner.status.classroom?.overlayFont==32 && menuItem()===liveItem)
                owner.callClass("pause")
                check("pause", await wait("currentState.paused"))
                owner.callClass("resume")
                check("resume", await wait("!currentState.paused"))
                owner.callClass("resize", 4)
                check("font", await wait("currentState.web_font===48"))
                owner.callClass("setTarget", "fr-FR")
                check("target", await wait("currentState.target==='fr-FR'"))
                owner.callClass("setUi", "es")
                check("language", await wait("UI_LANG==='es' && document.documentElement.lang==='es'"))
                owner.callClass("home")
                check("home", await wait("typeof B==='object' && !$('running').hidden && /^0:[0-5]\\d$/.test($('running-clock').textContent)"))
                check("toolbarHidden", owner.toolbar.isHidden)
                _ = await owner.js("show('settings-overlay');await syncLive();return 1")
                check("settingsFont", await wait("$('of').value==='32'"))
                _ = await owner.js("show('start');return true")
                let denied = await owner.js("""
                    $('audio-source').value='system';
                    B.audio={supported:true,permission:'denied',apps:[]};renderAudio();
                    LT.permissions({microphone:'granted',speech:'denied'});
                    const send=native,messages=[];native=m=>messages.push(m);
                    $('audio-settings')?.click();$('mic-settings').click();native=send;
                    const routes=messages.map(m=>m.pane).join('|');
                    const visible=!$('audio-access').hidden && !$('audio-settings')?.hidden && !$('mic-access').hidden;
                    return [visible,$('audio-request').hidden,routes].join('/');
                    """)
                print("denied routes=\(denied)")
                check("deniedRoutes", denied=="true/true/Privacy_AudioCapture|Privacy_SpeechRecognition")
                _ = await owner.js("$('startbtn').click(); return 1")
                check("return", await wait(native))
                _ = await owner.js("window.beforeReload=true; return 1")
                owner.web.reload()
                check("reload", await wait("!window.beforeReload && document.readyState==='complete' && " + native))
                check("singleToolbar", owner.window.contentView?.subviews.filter { $0 is ClassroomToolbar }.count == 1)
                // Hold the POST reply until the end event arrives on the independent SSE connection.
                _ = await owner.js("""
                    const postNow=post;
                    post=async (...args)=>{
                      const result=await postNow(...args);
                      if(args[1]?.action==='end'){
                        for(let i=0;i<100&&!currentState.ended;i++)await new Promise(r=>setTimeout(r,20));
                        window.receivedEndReply=true;
                      }
                      return result;
                    };return true;
                    """)
                _ = await owner.js("handle({type:'share',url:'https://fixture.invalid/'}); return 1")
                check("shareVisible", await wait("!$('share').hidden && !!shareUrl"))
                owner.callClass("end")
                check("ended", await wait("window.receivedEndReply && currentState.ended && !$('ended-actions').hidden"))
                _ = await owner.js("handle({type:'share',url:'https://late.invalid/'}); return 1")
                check("shareClosed", await wait("$('share').hidden && !shareUrl && !$('shareurl').hasAttribute('href')"))
                _ = await owner.js("window.beforeReload=true; return 1")
                owner.web.reload()
                check("endedReload", await wait("!window.beforeReload && currentState.ended && " + native))
                owner.callClass("home")
                check("bannerHidden", await wait("typeof B==='object' && $('running').hidden"))
                owner.refreshNativeStatus()
                for _ in 0..<60 where owner.status.classroom?.ended != true {
                    try? await Task.sleep(for: .milliseconds(50))
                }
                check("sameIdleMenu", liveItem != nil && menuItem()===liveItem && liveItem?.button?.title=="")
                owner.status.remove()
            case "homeEnd":
                owner.callClass("home")
                check("homeHasEnd", await wait("typeof B==='object' && !$('running').hidden && !$('running-end').disabled"))
                _ = await owner.js("$('running-end').click();return true")
                _ = await owner.js("for(let i=0;i<15&&!B.session.ended;i++){await checkSession();await new Promise(r=>setTimeout(r,50))}return true")
                check("homeEnded", await wait("B.session.ended && $('running').hidden"))
            case "motion":
                let result = await owner.js("""
                    instantUntil=0; setLive('first second'); const live=$('live'), word=live.firstChild;
                    const animation=getComputedStyle(word).animationName;
                    const blur=word.getAnimations()[0]?.effect?.getKeyframes().some(f=>f.filter?.includes('blur(6px)'));
                    setLive('first second third'); const reused=live.firstChild===word;
                    addEn({id:'one',en:'first second third',stamp:'0:01'});
                    const en=lines.get('one').querySelector('.en');
                    return JSON.stringify({animation,blur,reused,flash:!!en.querySelector('.in,.fix'),
                      text:en.textContent,hidden:document.hidden});
                    """)
                print("motion=\(result)")
                check("wordEffect", result.contains("\"animation\":\"lt-word\"") && result.contains("\"blur\":true")
                    || result.contains("\"animation\":\"lt-fade\""))
                check("noReplay", result.contains("\"reused\":true") && result.contains("\"flash\":false"))
                check("flattenFinal", await wait("!lines.get('one').querySelector('.en .w')"))
                let reduced = await owner.js("""
                    for(const rule of document.styleSheets[0].cssRules)
                      if(rule instanceof CSSMediaRule && rule.conditionText.includes('prefers-reduced-motion'))
                        rule.media.mediaText='all';
                    setLive('next word');const css=getComputedStyle($('live').firstChild);
                    return [css.animationName,css.filter,css.top].join('|');
                    """)
                print("reduced=\(reduced)")
                check("reducedStyle", reduced.hasPrefix("lt-fade|none|"))
                let replay = await owner.js("""
                    instantUntil=0;replaying=true;
                    addEn({id:'late',en:'This replay arrived after the timing window.',stamp:'0:02'});
                    const quiet=!lines.get('late').classList.contains('enter')&&!lines.get('late').querySelector('.w');
                    replaying=false;setLive('new live words');
                    const begins=!!$('live').querySelector('.w');
                    setSize(size+4);
                    const settled=!S.querySelector('.w.in,.w.fix,.ln.flip,.ln.enter');
                    let flips=0;const wrap=flip;flip=op=>{flips++;wrap(op)};
                    handle({type:'merge',id:'one',removed:'late',en:'first altered third'});
                    flip=wrap;
                    return [quiet,begins,settled,flips,!lines.has('late'),lines.get('one').querySelector('.en').textContent].join('|');
                    """)
                print("slow replay / resize / merge=\(replay)")
                check("replayMotionAndAtomicMerge", replay=="true|true|true|1|true|first altered third")

            default:
                let result = await owner.js("""
                    instantUntil=Infinity;
                    let scanned=0;
                    const query=box.querySelectorAll.bind(box);
                    box.querySelectorAll=(...args)=>{const rows=query(...args);scanned+=rows.length;return rows};
                    for(let i=0;i<1200;i++){
                      addEn({id:i,en:'Lecture sentence '+i,stamp:'00:01'});
                      addTranslation({id:i,translation:'第'+i+'句'});
                    }
                    return [lines.size,scanned,box.querySelectorAll('.w').length].join('|');
                    """)
                print("history rows|scanned|spans=\(result)")
                let stats = result.split(separator: "|").compactMap { Int($0) }
                check("history", stats.count==3 && stats[0]==1200 && stats[2]==0)
                check("boundedHighlightWork", stats.count==3 && stats[1]<1200*8)
                for replay in 0...3 {
                    if replay>0 {
                        _ = await owner.js("""
                            for(let i=0;i<1200;i++){
                              addEn({id:i,en:'Lecture sentence '+i,stamp:'00:01'});
                              addTranslation({id:i,translation:'第'+i+'句'});
                            }return true;
                            """)
                    }
                    try? await Task.sleep(for: .milliseconds(300))
                    let rows = await owner.js("return [lines.size,box.getElementsByTagName('*').length].join('|')")
                    print("replay=\(replay) rows|elements=\(rows)")
                    check("stableDOM", rows=="1200|4800")
                }
            }
            owner.window.orderOut(nil)
            owner.window.close()
            fflush(stdout)
            exit(failures == 0 ? 0 : 1)
        }
        app.run()
    }
}
