"use strict";

const byId = id => document.getElementById(id);
const video = byId("video");
const player = byId("player");
const play = byId("play");
const start = byId("start");
const seek = byId("seek");
const overlay = byId("overlay");
const switchButton = byId("code-toggle");
const full = byId("fullscreen");
const code = byId("cue-code");
const replyBlock = byId("reply-block");
const reply = byId("cue-reply");
const codeScroll = byId("code-scroll");
const cues = JSON.parse(byId("trace").textContent);
const tokenPattern = /#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:for|in|if|else|elif|return|not|and|or|def|lambda|True|False|None|import|from)\b|\brobot\.\w+|\b\d+(?:\.\d+)?\b/g;
let displayed = undefined;
let pendingSeek;
let codeAnimation = 0;

function duration() {
  return Number.isFinite(video.duration) ? video.duration : Number(seek.max);
}

function timeString(value) {
  const second = Math.floor(Math.max(0, value));
  return `${Math.floor(second / 60)}:${String(second % 60).padStart(2, "0")}`;
}

function highlight(line) {
  const fragment = document.createDocumentFragment();
  let previous = 0;
  for (const match of line.matchAll(tokenPattern)) {
    fragment.append(line.slice(previous, match.index));
    const token = document.createElement("span");
    token.textContent = match[0];
    token.className = match[0][0] === "#" ? "comment"
      : /^['"]/.test(match[0]) ? "string"
      : /^\d/.test(match[0]) ? "number"
      : match[0].startsWith("robot.") ? "action" : "keyword";
    fragment.append(token);
    previous = match.index + match[0].length;
  }
  fragment.append(line.slice(previous));
  return fragment;
}

function showCue(cue) {
  const hide = !cue || switchButton.getAttribute("aria-checked") !== "true";
  if (overlay.hidden !== hide) overlay.hidden = hide;
  if (displayed === cue) return;
  displayed = cue;
  byId("cue-label").textContent = cue ? `Turn ${String(cue.turn).padStart(2, "0")}` : "";
  reply.textContent = cue?.reply ?? "";
  replyBlock.hidden = !cue?.reply;
  code.replaceChildren();
  if (!cue) return;
  for (const [index, line] of cue.code.split("\n").entries()) {
    const row = document.createElement("span");
    row.className = "code-line";
    const lineNumber = document.createElement("span");
    lineNumber.className = "line-number";
    lineNumber.setAttribute("aria-hidden", "true");
    lineNumber.textContent = index + 1;
    const text = document.createElement("span");
    text.className = "code-text";
    text.append(highlight(line));
    row.append(lineNumber, text);
    code.append(row);
  }
  codeScroll.scrollTop = 0;
}

function updateCue() {
  const index = cues.findLastIndex(cue => cue.at <= video.currentTime + .008);
  showCue(cues[index]);
  return index;
}

function scrollCode(index) {
  if (index < 0 || overlay.hidden) return;
  const range = codeScroll.scrollHeight - codeScroll.clientHeight;
  if (range <= 0) return;
  const startAt = cues[index].at;
  const endAt = cues[index + 1]?.at ?? duration();
  const turnDuration = endAt - startAt;
  if (turnDuration <= 0) return;
  const hold = Math.min(.5, turnDuration / 4);
  const fraction = (video.currentTime - startAt - hold) / (turnDuration - 2 * hold);
  codeScroll.scrollTop = Math.round(range * Math.max(0, Math.min(1, fraction)));
}

function animateCode() {
  scrollCode(updateCue());
  codeAnimation = requestAnimationFrame(animateCode);
}

function update() {
  const elapsed = video.currentTime;
  const total = duration();
  const index = updateCue();
  seek.style.setProperty("--played", `${Math.min(elapsed / total * 100, 100)}%`);
  seek.value = elapsed;
  seek.setAttribute("aria-valuetext", timeString(elapsed));
  byId("time").textContent = `${timeString(elapsed)} / ${timeString(total)}`;
  return index;
}

function playbackState() {
  const playing = !video.paused && !video.ended;
  play.dataset.playing = playing;
  play.setAttribute("aria-label", playing ? "Pause" : "Play");
  start.hidden = playing || video.currentTime > .05;
  update();
  if (playing && !codeAnimation) {
    codeAnimation = requestAnimationFrame(animateCode);
  } else if (!playing && codeAnimation) {
    cancelAnimationFrame(codeAnimation);
    codeAnimation = 0;
  }
}

function togglePlayback() {
  if (!video.paused && !video.ended) {
    video.pause();
  } else {
    if (video.ended) video.currentTime = 0;
    video.play().catch(() => {
      byId("error").hidden = false;
    });
  }
}

function seekTo(value) {
  if (video.readyState >= 1) {
    video.currentTime = Math.min(value, duration());
    update();
  } else {
    pendingSeek = value;
  }
}

if (!document.fullscreenEnabled) full.hidden = true;
full.addEventListener("click", () => {
  const request = document.fullscreenElement ? document.exitFullscreen() : player.requestFullscreen();
  request.catch(() => {});
});
document.addEventListener("fullscreenchange", () => {
  full.setAttribute("aria-label", document.fullscreenElement ? "Exit full screen" : "Full screen");
});
switchButton.addEventListener("click", () => {
  switchButton.setAttribute("aria-checked", switchButton.getAttribute("aria-checked") !== "true");
  update();
});
play.addEventListener("click", togglePlayback);
start.addEventListener("click", togglePlayback);
video.addEventListener("click", togglePlayback);
seek.addEventListener("input", () => seekTo(Number(seek.value)));
video.addEventListener("loadedmetadata", () => {
  seek.max = duration();
  if (pendingSeek !== undefined) {
    seekTo(pendingSeek);
    pendingSeek = undefined;
  }
  update();
});
for (const event of ["play", "pause", "ended", "seeked"]) video.addEventListener(event, playbackState);
video.addEventListener("timeupdate", update);
video.addEventListener("seeking", () => scrollCode(update()));
video.addEventListener("error", () => { byId("error").hidden = false; });

video.controls = false;
byId("transport").hidden = false;
playbackState();
