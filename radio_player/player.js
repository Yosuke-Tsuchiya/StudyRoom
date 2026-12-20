const mounts = new WeakMap();

export default function ({ parentElement, data, setTriggerValue }) {
  const root = parentElement.querySelector(".radio");
  const previous = mounts.get(root);
  if (previous) {
    previous.send = setTriggerValue;
    clearTimeout(previous.cleanupTimer);
    return previous.scheduleCleanup;
  }

  const get = (name) => root.querySelector("." + name);
  const { channels, heartbeatMs } = data;
  const channelMenu = get("channel");
  const channelSummary = channelMenu.querySelector("summary");
  const channelOptions = get("channel-options");
  const nativeSelect = get("native-channel-select");
  const nativeIcon = get("native-channel-icon");
  const cover = get("cover");
  cover.addEventListener("error", () => { cover.hidden = true; });
  const equalizer = get("equalizer");
  equalizer.addEventListener("error", () => {
    equalizer.hidden = true;
    equalizer.removeAttribute("src");
  });
  const audio = get("audio");
  const play = get("play");
  const playLabel = play.querySelector(".button-label");
  const slider = get("volume");
  const volumeValue = get("volume-value");
  const mute = get("mute");
  const previousTrack = get("previous-track");
  const nextTrack = get("next-track");
  const status = get("status");
  const trackState = get("track-state");
  const trackLoop = get("track-loop");
  const playerId = crypto.randomUUID();
  const layout = (root.getRootNode().host ?? root).closest(".st-key-radio_rooms_layout");
  if (layout) {
    layout.dataset.radioPlaybackOwner = playerId;
    delete layout.dataset.radioPlayback;
  }
  const preferenceKey = "studyroom.radio.volume";
  const mount = { send: setTriggerValue };
  mounts.set(root, mount);

  let channelId;
  let trackIndex = 0;
  let volume = Number(slider.defaultValue);
  let lastReported = false;
  let lastAudible = false;
  let lastHeartbeat = 0;
  let bufferingSince = null;
  let trackTransition = false;
  let sourceVersion = 0;
  let audioContext;
  let gain;
  try {
    const saved = localStorage.getItem(preferenceKey);
    if (saved !== null && Number.isFinite(Number(saved))) {
      volume = Math.min(100, Math.max(0, Math.round(Number(saved))));
    }
  } catch {
    // Playback is available with browser storage disabled.
  }
  const volumeLocked = /iPhone|iPod/.test(navigator.userAgent)
    || (CSS.supports("selector(:volume-locked)") && audio.matches(":volume-locked"));
  const nativeVolumeSupported = !volumeLocked
    && Reflect.set(audio, "volume", .5) && audio.volume === .5;
  const AudioContextClass = window.AudioContext ?? window.webkitAudioContext;
  const useGain = !nativeVolumeSupported && Boolean(AudioContextClass);
  if (useGain) audio.crossOrigin = "anonymous";
  if (!nativeVolumeSupported && !useGain) {
    slider.disabled = true;
    volumeValue.textContent = "端末";
    volumeValue.title = "端末の音量ボタンで調整してください。";
  }
  applyVolume();

  function applyVolume() {
    if (nativeVolumeSupported) audio.volume = volume / 100;
    if (gain) gain.gain.setValueAtTime(audio.muted ? 0 : volume / 100, audioContext.currentTime);
    if (!slider.disabled) {
      slider.value = volume;
      volumeValue.value = volume + "%";
    }
  }

  function resumeAudioContext() {
    if (audioContext && audioContext.state !== "running") return audioContext.resume();
  }

  function report(playing) {
    const now = Date.now();
    const audible = playing && !audio.muted && (slider.disabled || volume > 0);
    if (layout?.dataset.radioPlaybackOwner === playerId) {
      const playback = playing ? (audible ? "playing" : "muted") : "paused";
      if (layout.dataset.radioPlayback !== playback) layout.dataset.radioPlayback = playback;
    }
    if (playing === lastReported && audible === lastAudible
      && (!playing || now - lastHeartbeat < heartbeatMs)) return;
    lastReported = playing;
    lastAudible = audible;
    lastHeartbeat = now;
    mount.send("playback", { player: playerId, channel: channelId, playing, audible });
  }

  function updatePlayback() {
    if (audio.ended && channels[channelId].tracks.length > 1 && !audio.error) return;
    const briefBuffer = lastReported && bufferingSince !== null
      && Date.now() - bufferingSince < 8000;
    const ready = !audio.paused && !audio.ended
      && (audio.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA || briefBuffer);
    const outputReady = !audioContext || audioContext.state === "running";
    report(outputReady && !audio.error && (ready || (trackTransition && briefBuffer)));
  }

  function updateControls() {
    play.classList.toggle("is-playing", !audio.paused);
    playLabel.textContent = audio.paused ? "再生" : "一時停止";
    const trackLabel = audio.paused ? "選択中の曲" : "再生中の曲";
    if (trackState.textContent !== trackLabel) trackState.textContent = trackLabel;
    mute.classList.toggle("is-muted", audio.muted);
    const muteLabel = audio.muted ? "ミュート解除" : "ミュート";
    mute.setAttribute("aria-label", muteLabel);
    mute.title = muteLabel;
  }

  async function startPlayback() {
    const version = sourceVersion;
    status.textContent = "";
    try {
      if (useGain && !audioContext) {
        audioContext = new AudioContextClass();
        gain = audioContext.createGain();
        applyVolume();
        audioContext.createMediaElementSource(audio).connect(gain);
        gain.connect(audioContext.destination);
        audioContext.addEventListener("statechange", updatePlayback);
      }
      if (!audio.hasAttribute("src")) audio.src = channels[channelId].tracks[trackIndex].audioUrl;
      await Promise.all([resumeAudioContext(), audio.play()]);
    } catch {
      if (sourceVersion === version && !audio.error) {
        trackTransition = false;
        status.textContent = "再生を開始できませんでした。もう一度お試しください。";
        updatePlayback();
      }
    }
  }

  function loadTrack(index, resume = false) {
    const { tracks } = channels[channelId];
    trackIndex = index;
    sourceVersion++;
    trackTransition = resume;
    bufferingSince = resume ? Date.now() : null;
    status.textContent = "";
    equalizer.hidden = true;
    const track = tracks[trackIndex];
    trackLoop.checked = false;
    audio.loop = tracks.length === 1;
    // On browsers with locked volume, attach the audio graph before loading the first track.
    if (!useGain || audioContext) audio.src = track.audioUrl;
    get("track-title").textContent = track.title || "";
    get("track-position").textContent = `${trackIndex + 1} / ${tracks.length}`;
    get("track-info").hidden = !track.title;
    previousTrack.hidden = nextTrack.hidden = tracks.length === 1;
    get("track-loop-control").hidden = tracks.length === 1;
    if (resume) startPlayback();
    updateControls();
  }

  function moveTrack(offset, resume) {
    const count = channels[channelId].tracks.length;
    loadTrack((trackIndex + offset + count) % count, resume);
  }

  function selectChannel(id) {
    if (channelId === id) return;
    audio.pause();
    report(false);
    channelId = id;
    root.dataset.channel = id;
    const channel = channels[channelId];
    channelSummary.querySelector(".channel-icon").textContent = channel.icon;
    channelSummary.querySelector(".channel-name").textContent = channel.name;
    nativeSelect.value = channelId;
    nativeIcon.textContent = channel.icon;
    for (const option of channelOptions.children) {
      option.setAttribute("aria-current", String(option.value === channelId));
    }
    loadTrack(0);
    const coverUrl = channel.coverUrl;
    cover.alt = channel.coverAlt || channel.name;
    cover.hidden = !coverUrl;
    if (coverUrl) cover.src = coverUrl;
    else cover.removeAttribute("src");
    if (channel.equalizerUrl) equalizer.src = channel.equalizerUrl;
    else equalizer.removeAttribute("src");
    get("description").textContent = channel.genre;
    const youtube = get("youtube");
    youtube.hidden = !channel.videoId;
    if (channel.videoId) youtube.href = "https://www.youtube.com/watch?v=" + channel.videoId;
    else youtube.removeAttribute("href");
  }

  for (const [id, channel] of Object.entries(channels)) {
    nativeSelect.add(new Option(channel.name, id));
    const option = document.createElement("button");
    option.type = "button";
    option.value = id;
    option.className = "channel-choice";
    const icon = document.createElement("span");
    icon.className = "channel-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = channel.icon;
    const name = document.createElement("span");
    name.className = "channel-name";
    name.textContent = channel.name;
    option.append(icon, name);
    option.addEventListener("click", () => {
      selectChannel(id);
      channelSummary.focus();
      channelMenu.open = false;
    });
    channelOptions.append(option);
  }
  nativeSelect.addEventListener("change", () => selectChannel(nativeSelect.value));
  channelMenu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && channelMenu.open) {
      event.preventDefault();
      channelSummary.focus();
      channelMenu.open = false;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    channelMenu.open = true;
    const options = Array.from(channelOptions.children);
    const index = options.indexOf(event.target);
    const next = index < 0
      ? options.findIndex((option) => option.value === channelId)
      : (index + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
    options[next].focus();
  });
  channelMenu.addEventListener("focusout", (event) => {
    if (event.relatedTarget && !channelMenu.contains(event.relatedTarget)) channelMenu.open = false;
  });
  function closeChannelMenu(event) {
    if (!event.composedPath().includes(channelMenu)) channelMenu.open = false;
  }
  document.addEventListener("pointerdown", closeChannelMenu);
  play.addEventListener("click", () => {
    if (!audio.paused) {
      trackTransition = false;
      audio.pause();
      return;
    }
    startPlayback();
  });
  previousTrack.addEventListener("click", () => moveTrack(-1, !audio.paused));
  nextTrack.addEventListener("click", () => moveTrack(1, !audio.paused));
  trackLoop.addEventListener("change", () => {
    audio.loop = trackLoop.checked || channels[channelId].tracks.length === 1;
  });
  function changeVolume() {
    const nextVolume = Number(slider.value);
    if (nextVolume === volume) return;
    volume = nextVolume;
    applyVolume();
    updatePlayback();
    try { localStorage.setItem(preferenceKey, String(volume)); } catch {}
  }
  slider.addEventListener("input", changeVolume);
  slider.addEventListener("change", changeVolume);
  mute.addEventListener("click", () => {
    audio.muted = !audio.muted;
    applyVolume();
    updatePlayback();
  });
  audio.addEventListener("waiting", () => {
    bufferingSince ??= Date.now();
    equalizer.hidden = true;
  });
  audio.addEventListener("playing", () => {
    trackTransition = false;
    bufferingSince = null;
    status.textContent = "";
    equalizer.hidden = audio.paused || !equalizer.hasAttribute("src");
  });
  audio.addEventListener("pause", () => { equalizer.hidden = true; });
  audio.addEventListener("error", () => {
    status.textContent = "音源を読み込めませんでした。";
    equalizer.hidden = true;
    updatePlayback();
  });
  audio.addEventListener("ended", () => {
    equalizer.hidden = true;
    if (!audio.loop && channels[channelId].tracks.length > 1) moveTrack(1, true);
    else updateControls();
    updatePlayback();
  });
  for (const event of ["play", "playing", "pause", "volumechange"]) {
    audio.addEventListener(event, () => {
      if (event === "volumechange") {
        if (nativeVolumeSupported) volume = Math.round(audio.volume * 100);
        applyVolume();
      }
      updateControls();
      updatePlayback();
    });
  }
  function resumeOnReturn() {
    if (!document.hidden && !audio.paused) resumeAudioContext()?.catch(() => {});
  }
  document.addEventListener("visibilitychange", resumeOnReturn);
  const poll = setInterval(updatePlayback, 1000);
  selectChannel(Object.keys(channels)[0]);

  mount.scheduleCleanup = () => {
    mount.cleanupTimer = setTimeout(() => {
      mounts.delete(root);
      clearInterval(poll);
      document.removeEventListener("pointerdown", closeChannelMenu);
      document.removeEventListener("visibilitychange", resumeOnReturn);
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      if (audioContext) {
        audioContext.removeEventListener("statechange", updatePlayback);
        audioContext.close().catch(() => {});
      }
      if (layout?.dataset.radioPlaybackOwner === playerId) {
        delete layout.dataset.radioPlaybackOwner;
        delete layout.dataset.radioPlayback;
      }
    }, 0);
  };
  return mount.scheduleCleanup;
}
