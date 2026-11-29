// Sounds on the Town page: the door's creak and thump as the resident goes in or out
// (town.js says when, with a "resident-door" event). This has to be JavaScript: sound
// can only be made in the browser. It is made there too, with the Web Audio API, so
// there are no sound files. It is off until the speaker in the header's corner is
// pressed, which plays the door once, so it can be heard at once; the choice is
// remembered in this browser, and a page loaded with it on stays quiet until it is
// first clicked, since browsers let a page play sound only after that: meanwhile the
// speaker shows dimmed, saying so. Nothing plays while the tab is hidden. It is loaded
// as a module, so its names are its own.

const button = document.getElementById("sound-toggle");
// Where the choice is remembered in this browser, and how loud the door is at most
// (from 0 to 1).
const KEPT = "hearth sound";
const VOLUME = 0.3;
// The speaker as it shows on and off: emoji, made from their code points so this
// file stays plain ASCII (a speaker with sound waves, and one crossed out).
const SPEAKER_ON = String.fromCodePoint(0x1f50a);
const SPEAKER_OFF = String.fromCodePoint(0x1f507);

let on = remembered() === "on";
// The browser's sound, made on the first click (browsers allow no sooner).
let ear = null;

function remembered() {
  try {
    return window.localStorage.getItem(KEPT);
  } catch (error) {
    return null; // a browser that keeps nothing: off each time
  }
}

function remember(choice) {
  try {
    window.localStorage.setItem(KEPT, choice);
  } catch (error) {
    // a browser that keeps nothing: the choice lasts until the page is left
  }
}

// The speaker as the choice stands: on or off, and dimmed while it is on but the
// browser is not yet letting the page play sound (until the page is clicked). Its
// titles, in the page's language, come with it (its data- attributes).
function showChoice() {
  if (button) {
    const waiting = on && (ear === null || ear.state !== "running");
    const words = button.dataset;
    button.textContent = on ? SPEAKER_ON : SPEAKER_OFF;
    button.classList.toggle("waiting", waiting);
    if (waiting) {
      button.title = words.waiting;
    } else {
      button.title = on ? words.on : words.off;
    }
    button.setAttribute("aria-pressed", String(on));
  }
}

// Make the browser's sound, or wake it, as only a click may; ready once the promise
// it gives is.
function wake() {
  if (ear === null) {
    ear = new AudioContext();
    ear.addEventListener("statechange", showChoice);
  }
  return ear.state === "running" ? Promise.resolve() : ear.resume();
}

// A creak: a rough tone sliding down and wavering, through a narrow filter, so it
// sounds like old wood.
function creak(at) {
  const tone = ear.createOscillator();
  tone.type = "sawtooth";
  tone.frequency.setValueAtTime(220, at);
  tone.frequency.exponentialRampToValueAtTime(140, at + 0.35);
  const waver = ear.createOscillator();
  waver.frequency.value = 28;
  const depth = ear.createGain();
  depth.gain.value = 18;
  waver.connect(depth).connect(tone.frequency);
  const narrow = ear.createBiquadFilter();
  narrow.type = "bandpass";
  narrow.frequency.value = 900;
  narrow.Q.value = 6;
  const level = ear.createGain();
  level.gain.setValueAtTime(0.0001, at);
  level.gain.exponentialRampToValueAtTime(VOLUME * 0.6, at + 0.05);
  level.gain.exponentialRampToValueAtTime(0.0001, at + 0.4);
  tone.connect(narrow).connect(level).connect(ear.destination);
  tone.start(at);
  waver.start(at);
  tone.stop(at + 0.45);
  waver.stop(at + 0.45);
}

// A thump: a short burst of noise, low and soft, as the door shuts.
function thump(at) {
  const length = Math.floor(ear.sampleRate * 0.2);
  const noise = ear.createBuffer(1, length, ear.sampleRate);
  const samples = noise.getChannelData(0);
  for (let n = 0; n < length; n += 1) {
    samples[n] = (Math.random() * 2 - 1) * (1 - n / length);
  }
  const burst = ear.createBufferSource();
  burst.buffer = noise;
  // Low enough to sound like wood, high enough for a laptop's small speakers.
  const low = ear.createBiquadFilter();
  low.type = "lowpass";
  low.frequency.value = 450;
  const level = ear.createGain();
  level.gain.setValueAtTime(VOLUME * 2, at);
  level.gain.exponentialRampToValueAtTime(0.0001, at + 0.2);
  burst.connect(low).connect(level).connect(ear.destination);
  burst.start(at);
}

function door() {
  if (!on || ear === null || ear.state !== "running" || document.hidden) {
    return;
  }
  const at = ear.currentTime + 0.02;
  creak(at);
  thump(at + 0.4);
}

if (button) {
  button.addEventListener("click", () => {
    on = !on;
    remember(on ? "on" : "off");
    showChoice();
    if (on) {
      // Turned on, the door plays once, so it is heard at once.
      wake().then(door);
    }
  });
}
// A page loaded with the sound on wakes it at its first click anywhere.
document.addEventListener("pointerdown", () => {
  if (on) {
    wake();
  }
});
document.addEventListener("resident-door", door);
showChoice();
