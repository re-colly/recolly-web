"use client";

import { useEffect, useRef, useState } from "react";

const MAX_SECONDS = 120;
const RATE = 16_000;

/** 16 kHz mono WAV: both AI providers accept it, whatever format this browser records in. */
async function toWav(recording: Blob): Promise<Blob> {
  const ctx = new AudioContext();
  try {
    const decoded = await ctx.decodeAudioData(await recording.arrayBuffer());
    const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * RATE), RATE);
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start();
    const samples = (await offline.startRendering()).getChannelData(0);

    const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
    const text = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
    text(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    text(8, "WAVEfmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // one channel
    view.setUint32(24, RATE, true);
    view.setUint32(28, RATE * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    text(36, "data");
    view.setUint32(40, samples.length * 2, true);
    samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));
    return new Blob([view], { type: "audio/wav" });
  } finally {
    void ctx.close();
  }
}

type VoiceState = "idle" | "recording" | "writing";

/** Records from the microphone, then hands the recording to `transcribe`. */
export function useVoiceNote(transcribe: (wav: Blob) => Promise<string>, onText: (text: string) => void) {
  const [state, setState] = useState<VoiceState>("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const cancelled = useRef(false);
  const starting = useRef(false);

  useEffect(() => {
    if (state !== "recording") return;
    const began = Date.now();
    const timer = setInterval(() => {
      const s = Math.floor((Date.now() - began) / 1000);
      setSeconds(s);
      if (s >= MAX_SECONDS) recorder.current?.stop();
    }, 250);
    return () => clearInterval(timer);
  }, [state]);

  // Leaving the page turns the microphone off.
  useEffect(() => {
    cancelled.current = false;
    return () => {
      cancelled.current = true;
      recorder.current?.stop();
    };
  }, []);

  async function start() {
    if (starting.current) return;
    starting.current = true;
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const off = () => stream.getTracks().forEach((t) => t.stop());
      if (cancelled.current) return off();
      const rec = new MediaRecorder(stream);
      const parts: Blob[] = [];
      rec.ondataavailable = (e) => parts.push(e.data);
      rec.onstop = async () => {
        off();
        recorder.current = null;
        if (cancelled.current) return;
        setState("writing");
        try {
          const text = await transcribe(await toWav(new Blob(parts, { type: rec.mimeType })));
          if (cancelled.current) return;
          if (text) onText(text);
          else setError("Recolly didn't hear any words. Try again closer to the microphone.");
        } catch (e) {
          setError((e as Error).message);
        }
        setState("idle");
      };
      recorder.current = rec;
      rec.start();
      setSeconds(0);
      setState("recording");
    } catch {
      setError("Recolly can't use your microphone. Allow it in your browser's site settings, then try again.");
    } finally {
      starting.current = false;
    }
  }
  return { state, seconds, error, start: () => void start(), stop: () => recorder.current?.stop(), clearError: () => setError(null) };
}
