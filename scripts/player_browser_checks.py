"""Real media/player checks using generated video, without camera access."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit


def check_recordings_player(context, root):
    static = root / "custom_components/xsense/frontend"

    def asset(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            route.fulfill(body="<html><body style='margin:0'></body></html>", content_type="text/html")
            return
        if path.startswith("/media/"):
            media = root / "tests/fixtures/recordings-player" / Path(path).name
            if media.is_file():
                mime = {".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t", ".mp4": "video/mp4"}[media.suffix]
                route.fulfill(body=media.read_bytes(), content_type=mime)
                return
        prefix = "/xsense_recordings_static/"
        target = (static / path.removeprefix(prefix)).resolve()
        if path.startswith(prefix) and target.is_relative_to(static.resolve()) and target.is_file():
            mime = {".js": "application/javascript", ".css": "text/css", ".svg": "image/svg+xml"}.get(target.suffix)
            route.fulfill(body=target.read_bytes(), content_type=mime or "application/octet-stream")
        else:
            route.abort()

    context.route("http://xsense.test/**", asset)
    page = context.new_page()
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.goto("http://xsense.test/")
    page.add_script_tag(path=str(static / "recordings-player.js"))
    page.add_script_tag(path=str(static / "recordings-panel.js"))
    page.evaluate("""async () => {
      const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;
      const drawing=canvas.getContext('2d'),stream=canvas.captureStream(20),chunks=[];
      const recorder=new MediaRecorder(stream,{mimeType:'video/webm'});
      recorder.ondataavailable=e=>chunks.push(e.data);
      recorder.start();let frame=0;
      const paint=setInterval(()=>{drawing.fillStyle=frame++%2?'#23766c':'#874650';drawing.fillRect(0,0,640,360)},50);
      await new Promise(resolve=>setTimeout(resolve,1400));
      await new Promise(resolve=>{recorder.onstop=resolve;recorder.stop()});
      clearInterval(paint);stream.getTracks().forEach(track=>track.stop());
      window.fixtureVideo=new Blob(chunks,{type:'video/webm'});
      const fetchOriginal=window.fetch;
      window.fetch=(url,options)=>String(url).includes('/fixture/')
        ? Promise.resolve(new Response(window.fixtureVideo,{headers:{'Content-Type':'video/webm'}}))
        : fetchOriginal(url,options);
      window.panel=document.createElement('xsense-recordings-panel');
      window.clips=[0,1,2].map(i=>({entry_id:'entry',serial:'camera',date:'2026-09-09',
        start:1788940800+i*20,end:1788940800+i*20+2,duration:2,playback_url:'/fixture/'+i}));
      panel.data={cameras:[{entry_id:'entry',serial:'camera',name:'Garden',dates:['2026-09-09'],clips}]};
      panel.selectedCameraKey='entry:camera';panel.selectedDate='2026-09-09';
      panel._hass={language:'en',config:{time_zone:'UTC'},locale:{language:'en',time_format:'24'},callApi:async()=>({})};
      panel.logPanelEvent=()=>{};panel.signPath=async path=>path;
      document.body.append(panel);await panel.openClip(clips[0],{offset:0.2,autoplay:false});
    }""")
    page.wait_for_function("panel.shadowRoot.querySelector('video-neutral-skin')?.shadowRoot && !panel.shadowRoot.getElementById('viewer-video').controls && panel.shadowRoot.getElementById('viewer-video').readyState >= 2 && !panel.pendingPlaybackSeek")
    assert page.evaluate("panel.shadowRoot.getElementById('viewer-video').paused")
    result = page.evaluate("""async () => {
      const video=panel.shadowRoot.getElementById('viewer-video');
      const seek=panel.shadowRoot.getElementById('recording-seek');
      seek.value=String(clips[0].start+8);seek.dispatchEvent(new Event('input'));seek.dispatchEvent(new Event('change'));
      const gap=panel.shadowRoot.getElementById('playback-status').textContent;
      await panel.seekRecording(clips[0].start+0.6,false);
      const same=video===panel.shadowRoot.getElementById('viewer-video');
      window.supersededVideo=video;
      const paused=video.paused;
      const surface=video.closest('.video-surface');
      surface.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,deltaY:-120,clientX:200,clientY:150,cancelable:true}));
      const zoom=video.style.transform;
      const control=panel.shadowRoot.querySelector('video-neutral-skin').shadowRoot.querySelector('media-play-button');
      control.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,composed:true,button:0,pointerType:'touch',pointerId:90,clientX:80,clientY:80}));
      surface.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,pointerType:'touch',pointerId:90,clientX:140,clientY:80}));
      surface.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,pointerType:'touch',pointerId:90}));
      const controlsUnaffected=video.style.transform===zoom;
      surface.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}));
      surface.dispatchEvent(new PointerEvent('pointerdown',{button:0,pointerType:'touch',pointerId:11,clientX:100,clientY:100}));
      surface.dispatchEvent(new PointerEvent('pointerdown',{button:0,pointerType:'touch',pointerId:12,clientX:150,clientY:100}));
      surface.dispatchEvent(new PointerEvent('pointermove',{pointerType:'touch',pointerId:12,clientX:200,clientY:100}));
      const pinch=video.style.transform.includes('scale(2)');
      for(const pointerId of [11,12]) surface.dispatchEvent(new PointerEvent('pointercancel',{pointerType:'touch',pointerId}));
      panel.shadowRoot.getElementById('timeline-in').click();
      const zoomed=Number(seek.max)-Number(seek.min);
      panel.shadowRoot.getElementById('timeline-reset').click();
      const full=Number(seek.max)-Number(seek.min);
      await panel.seekRecording(clips[1].start+0.4,false);
      return {gap,same,paused,zoom,zoomed,full,controlsUnaffected,pinch};
    }""")
    assert result["gap"] == "No recording at this time", result
    assert result["same"] and result["paused"] and "scale(" in result["zoom"], result
    assert result["controlsUnaffected"], result
    assert result["pinch"], result
    assert result["zoomed"] < result["full"], result
    page.wait_for_function("panel.selectedClip.start === clips[1].start && !panel.pendingPlaybackSeek && panel.shadowRoot.getElementById('viewer-video').readyState >= 2")
    assert page.evaluate("panel.shadowRoot.getElementById('viewer-video').paused")
    page.evaluate("""() => {
      Object.defineProperty(supersededVideo,'ended',{value:true,configurable:true});
      supersededVideo.dispatchEvent(new Event('playing'));supersededVideo.dispatchEvent(new Event('ended'));
    }""")
    assert page.evaluate("panel.selectedClip.start === clips[1].start"), "Old clip must not advance the new selection"
    assert abs(page.evaluate("panel.shadowRoot.getElementById('viewer-video').currentTime") - 0.4) < 0.1
    page.evaluate("""() => {
      const video=panel.shadowRoot.getElementById('viewer-video');
      video.currentTime=video.duration;video.dispatchEvent(new Event('ended'));
    }""")
    page.wait_for_timeout(150)
    assert page.evaluate("panel.selectedClip.start === clips[1].start"), "Paused end seek must not advance"
    # Play the middle clip through its natural end: the next clip starts once.
    page.evaluate("""() => {const video=panel.shadowRoot.getElementById('viewer-video');video.currentTime=0.2;video.play()}""")
    page.wait_for_function("panel.selectedClip.start === clips[2].start")
    page.wait_for_function("panel.shadowRoot.getElementById('viewer-video').ended")
    assert page.evaluate("panel.selectedClip.start === clips[2].start")
    page.evaluate("""() => {
      const original=HTMLMediaElement.prototype.canPlayType;
      HTMLMediaElement.prototype.canPlayType=function(type) {
        return window.forceHlsJs && type==='application/vnd.apple.mpegurl' ? '' : original.call(this,type);
      };
    }""")
    for filename, mode in (("clip.mp4", "mp4"), ("clip.m3u8", "auto"), ("clip.m3u8", "hls-js")):
        page.evaluate("""async ({filename,mode}) => {
          window.forceHlsJs=mode==='hls-js';
          panel.disposePlaybackResources();
          await panel.openClip({...clips[0],playback_url:'/media/'+filename},{offset:0.4,autoplay:false});
        }""", {"filename": filename, "mode": mode})
        page.wait_for_function("panel.shadowRoot.getElementById('viewer-video').readyState >= 2 && !panel.pendingPlaybackSeek")
        assert page.evaluate("panel.shadowRoot.getElementById('viewer-video').videoWidth") == 160
        assert page.evaluate("panel.shadowRoot.getElementById('viewer-video').paused")
        details = page.evaluate("""() => ({instances:panel.hlsInstances.size,type:panel.playbackTypes.get(panel.playbackKey(panel.selectedClip)),
          native:panel.shadowRoot.getElementById('viewer-video').canPlayType('application/vnd.apple.mpegurl')})""")
        assert details["type"] == ("blob" if mode == "mp4" else "hls"), (mode, details)
        assert details["instances"] == (1 if mode == "hls-js" or mode == "auto" and not details["native"] else 0), (mode, details)
        page.evaluate("panel.seekRecording(clips[0].start+0.7,false)")
        page.wait_for_function("Math.abs(panel.shadowRoot.getElementById('viewer-video').currentTime-0.7)<0.1")
    # Cancellation must neither seek nor suppress the following keyboard seek.
    page.evaluate("""() => {
      const slider=panel.shadowRoot.getElementById('recording-seek');
      slider.dispatchEvent(new PointerEvent('pointerdown'));slider.value=String(clips[1].start+0.3);
      slider.dispatchEvent(new Event('input'));slider.dispatchEvent(new PointerEvent('pointercancel'));
      slider.dispatchEvent(new Event('change'));
    }""")
    assert page.evaluate("panel.selectedClip.start === clips[0].start")
    page.evaluate("""() => {
      const slider=panel.shadowRoot.getElementById('recording-seek');slider.value=String(clips[1].start+0.3);
      slider.dispatchEvent(new Event('input'));slider.dispatchEvent(new Event('change'));
    }""")
    page.wait_for_function("panel.selectedClip.start === clips[1].start && !panel.pendingPlaybackSeek")
    # Exercise the delayed feedback state without relying on WAN timing.
    feedback = page.evaluate("""() => {
      const video=panel.shadowRoot.getElementById('viewer-video');
      Object.defineProperty(video,'paused',{value:false,configurable:true});
      Object.defineProperty(video,'readyState',{value:1,configurable:true});
      const schedule=window.setTimeout;let callback,delay;
      window.setTimeout=(fn,ms,...args)=>{if(ms===1200){callback=fn;delay=ms;return 0}return schedule(fn,ms,...args)};
      video.dispatchEvent(new Event('waiting'));
      window.setTimeout=schedule;callback();
      return {delay,text:panel.shadowRoot.getElementById('playback-status').textContent};
    }""")
    assert feedback == {"delay": 1200, "text": "Waiting for video"}, feedback
    page.evaluate("""() => {
      const video=panel.shadowRoot.getElementById('viewer-video');
      delete video.paused;delete video.readyState;video.dispatchEvent(new Event('canplay'));
    }""")
    assert page.evaluate("panel.shadowRoot.getElementById('playback-status').hidden")
    blocked = page.evaluate("""() => {
      panel.playerUI.playBlocked();
      panel.shadowRoot.getElementById('viewer-video').dispatchEvent(new Event('canplay'));
      return panel.shadowRoot.getElementById('playback-status').textContent;
    }""")
    assert blocked == "Tap play to start"
    page.evaluate("panel.shadowRoot.getElementById('viewer-video').dispatchEvent(new Event('playing'))")
    assert page.evaluate("panel.shadowRoot.getElementById('playback-status').hidden")
    page.evaluate("panel.shadowRoot.querySelector('video-neutral-skin').shadowRoot.querySelector('media-fullscreen-button').click()")
    page.wait_for_function("document.fullscreenElement !== null")
    page.evaluate("document.exitFullscreen()")
    page.wait_for_function("document.fullscreenElement === null")
    # Test actual Video.js controls, not just our wrapper's translated labels.
    labels = json.loads((root / "tests/fixtures/player_localization_labels.json").read_text())
    page.evaluate("""() => {
      window.localizedVideo=panel.shadowRoot.getElementById('viewer-video');
      localizedVideo.pause();
    }""")
    for language, expected in labels.items():
        page.evaluate("""language => {
          panel.hass={...panel._hass,language,locale:{...panel._hass.locale,language}};
          panel.error={key:'recordingInUse'};
          panel.notice={key:'cacheClearSummary',params:{deleted:2,remaining:3}};
          panel.data.warning='Using stale recordings cache: DNS_DETAIL_123';
          panel.renderLocaleChange();
        }""", language)
        page.wait_for_function("""expected => {
          const skin=panel.shadowRoot.querySelector('video-neutral-skin')?.shadowRoot;
          return skin?.querySelector('media-play-button')?.getAttribute('aria-label')===expected.play &&
            skin?.querySelector('media-fullscreen-button')?.getAttribute('aria-label')===expected.fullscreen;
        }""", arg=expected)
        assert page.evaluate("panel.shadowRoot.querySelector('media-i18n').lang") == expected["tag"], language
        assert page.evaluate("localizedVideo===panel.shadowRoot.getElementById('viewer-video')"), language
        actual_mute = page.evaluate("""() =>
          panel.shadowRoot.querySelector('video-neutral-skin').shadowRoot
            .querySelector('media-mute-button')?.getAttribute('aria-label')""")
        if actual_mute is not None:
            assert actual_mute in {expected["mute"], expected["unmute"]}, (language, actual_mute)
        assert page.evaluate("""() => {
          const text=panel.shadowRoot.getElementById('messages').textContent;
          return text.includes(panel.t('recordingInUse')) &&
            text.includes(panel.t('staleCache',{error:'DNS_DETAIL_123'})) &&
            !text.includes('[object Object]');
        }"""), language
    page.evaluate("""() => {
      panel.error='';panel.notice='';delete panel.data.warning;
      panel.hass={...panel._hass,language:'en',locale:{...panel._hass.locale,language:'en'}};
    }""")
    print(f"Passed native Video.js controls and live warnings in {len(labels)} HA-supported languages")
    for width in (1440, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 900})
        for dark in (False, True):
            page.evaluate("""dark => {
              document.body.style.cssText=`margin:0;--primary-text-color:${dark?'#eee':'#202020'};--primary-background-color:${dark?'#151515':'#fafafa'};--card-background-color:${dark?'#252525':'#fff'};--divider-color:${dark?'#666':'#ccc'}`;
            }""", dark)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, dark)
            for language in page.evaluate("Object.keys(TRANSLATIONS)"):
                page.evaluate("""language => {
                  panel.hass={...panel._hass,language,locale:{...panel._hass.locale,language}};
                }""", language)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, dark, language)
            page.evaluate("panel.hass={...panel._hass,language:'en',locale:{...panel._hass.locale,language:'en'}}")
            directory = os.getenv("XSENSE_PLAYER_SCREENSHOT_DIR")
            if directory:
                Path(directory).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(Path(directory) / f"player-{width}-{'dark' if dark else 'light'}.png"))
    page.evaluate("""() => {window.oldVideo=panel.shadowRoot.getElementById('viewer-video');panel.remove();oldVideo.dispatchEvent(new Event('ended'))}""")
    assert page.evaluate("panel.playerUI === null && panel.playbackUrls.size === 0 && panel.hlsInstances.size === 0")
    assert all(url.startswith(("http://xsense.test/", "blob:", "data:")) for url in requests), requests
    page.close()
    check_videojs_recovery(context, static)
    context.unroute("http://xsense.test/**", asset)
    print("Passed enhanced player, decoded MP4/HLS, gap/paused/cross-clip seeks, cancellation, zoom, automatic next, teardown and 38-locale light/dark responsive checks")


def check_videojs_recovery(context, static):
    """A failed optional player load keeps native playback and can be retried."""
    page = context.new_page()
    failed = []

    def reject_bundle(route):
        failed.append(route.request.url)
        route.abort()

    pattern = "**/vendor/videojs/videojs.min.js*"
    page.route(pattern, reject_bundle)
    page.goto("http://xsense.test/")
    page.add_script_tag(path=str(static / "recordings-player.js"))
    page.add_script_tag(path=str(static / "recordings-panel.js"))
    page.evaluate("""async () => {
      window.panel=document.createElement('xsense-recordings-panel');
      window.clip={entry_id:'entry',serial:'camera',date:'2026-09-09',
        start:1788940800,end:1788940802,duration:2,playback_url:'/media/clip.mp4'};
      panel.data={cameras:[{entry_id:'entry',serial:'camera',name:'Garden',dates:[clip.date],clips:[clip]}]};
      panel.selectedCameraKey='entry:camera';panel.selectedDate=clip.date;
      panel._hass={language:'en',config:{time_zone:'UTC'},locale:{language:'en',time_format:'24'}};
      panel.load=async()=>false;panel.logPanelEvent=()=>{};panel.signPath=async path=>path;
      document.body.append(panel);await panel.openClip(clip,{autoplay:false});
    }""")
    page.wait_for_function("panel.shadowRoot.getElementById('viewer-video')?.readyState >= 2 && !document.querySelector('script[src*=\"vendor/videojs\"]')")
    assert failed, "The optional player request must actually fail"
    assert page.evaluate("panel.shadowRoot.getElementById('viewer-video').controls")
    page.unroute(pattern, reject_bundle)
    page.evaluate("""() => {
      panel.pendingPlaybackSeek={key:panel.playbackKey(clip),offset:0,autoplay:false};panel.render();
    }""")
    page.wait_for_function("panel.shadowRoot.querySelector('video-neutral-skin')?.shadowRoot && !panel.shadowRoot.getElementById('viewer-video').controls")
    page.evaluate("""() => {
      window.recoveredVideo=panel.shadowRoot.getElementById('viewer-video');
      panel.hass={...panel._hass,language:'de',locale:{...panel._hass.locale,language:'de'}};
    }""")
    page.wait_for_function("panel.shadowRoot.querySelector('video-neutral-skin').shadowRoot.querySelector('media-play-button')?.getAttribute('aria-label') === 'Wiedergabe'")
    assert page.evaluate("recoveredVideo === panel.shadowRoot.getElementById('viewer-video')")
    page.evaluate("panel.remove()")
    assert page.evaluate("panel.playerUI === null && panel.playbackUrls.size === 0")
    page.close()
