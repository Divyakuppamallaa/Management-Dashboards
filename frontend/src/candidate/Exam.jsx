import { ErrorState } from "../components/shared/ErrorState";
import { LoadingState } from "../components/shared/LoadingState";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { Feedback } from "../Auth";
import { useAction, useData } from "../hooks";

function stopStreams(streams) {
  streams.forEach(stream => stream.getTracks().forEach(track => track.stop()));
}

function record(stream, path, kind, session, mimeType, onError) {
  const recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: kind === "screen" ? 900000 : 450000 });
  let sequence = 0;
  let uploads = Promise.resolve();
  let failed = false;
  recorder.ondataavailable = ({ data }) => {
    if (!data.size) return;
    const url = [path, "recordings", kind, session, sequence++].join("/");
    uploads = uploads.then(async () => {
      if (failed) return;
      for (let retry = 0; retry < 3; retry += 1) {
        try {
          await api(url, { method: "PUT", body: data });
          return;
        } catch (error) {
          if (retry === 2 || (error.status && error.status < 500)) {
            failed = true;
            onError(kind + " recording upload failed. Restart sharing to continue.");
            return;
          }
          await new Promise(resolve => setTimeout(resolve, 500 * (retry + 1)));
        }
      }
    });
  };
  function finish() {
    if (recorder.state === "inactive") return uploads;
    return new Promise(resolve => {
      recorder.addEventListener("stop", () => resolve(uploads), { once: true });
      recorder.stop();
    });
  }
  recorder.addEventListener("error", () => onError(kind + " recording stopped. Restart sharing to continue."));
  return { recorder, finish };
}

function endCapture(capture) {
  const active = capture.current;
  capture.current = null;
  if (!active) return Promise.resolve();
  const uploads = active.recorders.map(item => item.finish());
  stopStreams(active.streams);
  return Promise.all(uploads);
}

export default function Exam() {
  const { id } = useParams();
  const path = "/api/candidate/applications/" + id + "/exam";
  const source = useData(path);
  const action = useAction();
  const capture = useRef(null);
  const pendingStart = useRef(0);
  const saving = useRef(Promise.resolve());
  const latest = useRef({});
  const [view, setView] = useState(null);
  const [answers, setAnswers] = useState({});
  const [sharing, setSharing] = useState(false);
  const [error, setError] = useState("");
  const [clock, setClock] = useState(() => Date.now());
  const [consent, setConsent] = useState(false);
  const exam = view ?? source.data;
  const deadline = exam?.deadline;
  const finished = exam?.submitted || Boolean(deadline && clock >= Date.parse(deadline));

  useEffect(() => {
    const interval = setInterval(() => setClock(Date.now()), 1000);
    return () => {
      clearInterval(interval);
      pendingStart.current += 1;
      endCapture(capture);
    };
  }, []);
  useEffect(() => { if (finished) endCapture(capture); }, [finished]);

  useEffect(() => {
    if (!sharing || finished) return undefined;
    function log(event) {
      api(path + "/activity", { method: "POST", body: { event } }).catch(() => {});
    }
    function visibility() { if (document.hidden) log("tab hidden"); }
    function fullscreen() { if (!document.fullscreenElement) log("exited full screen"); }
    document.addEventListener("visibilitychange", visibility);
    document.addEventListener("fullscreenchange", fullscreen);
    return () => {
      document.removeEventListener("visibilitychange", visibility);
      document.removeEventListener("fullscreenchange", fullscreen);
    };
  }, [sharing, finished, path]);

  function start() {
    action.run(async () => {
      const mimeType = ["video/webm;codecs=vp8", "video/webm"].find(type => globalThis.MediaRecorder?.isTypeSupported(type));
      if (!mimeType || !navigator.mediaDevices?.getDisplayMedia || !navigator.mediaDevices?.getUserMedia) {
        throw new Error("This exam requires a browser with screen sharing, webcam access, and WebM recording.");
      }
      const streams = [];
      const recorders = [];
      const startId = ++pendingStart.current;
      setError("");
      try {
        streams.push(await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: { ideal: 12, max: 15 } }, audio: false }));
        if (startId !== pendingStart.current) return stopStreams(streams);
        streams.push(await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, frameRate: { ideal: 12, max: 15 } }, audio: false }));
        if (startId !== pendingStart.current) return stopStreams(streams);
        const session = crypto.randomUUID();
        function interrupted(message) {
          if (capture.current?.session !== session) return;
          setError(message);
          setSharing(false);
          endCapture(capture);
        }
        recorders.push(record(streams[0], path, "screen", session, mimeType, interrupted));
        recorders.push(record(streams[1], path, "webcam", session, mimeType, interrupted));
        const started = await api(path + "/start", { method: "POST", body: { accepted: true } });
        if (startId !== pendingStart.current || started.submitted) {
          stopStreams(streams);
          if (startId === pendingStart.current) setView(started);
          return;
        }
        if (streams.some(stream => stream.getVideoTracks().some(track => track.readyState === "ended"))) {
          throw new Error("Screen or camera sharing ended. Start sharing again to open the exam.");
        }
        capture.current = { session, recorders, streams };
        streams.forEach((stream, index) => stream.getVideoTracks().forEach(track => {
          track.addEventListener("ended", () => {
            if (capture.current?.session !== session) return;
            const event = index === 0 ? "screen sharing stopped" : "webcam disconnected";
            api(path + "/activity", { method: "POST", body: { event } }).catch(() => {});
            interrupted("Sharing stopped. The exam timer is still running.");
          });
        }));
        recorders.forEach(item => item.recorder.start(6000));
        latest.current = started.answers;
        setAnswers(started.answers);
        setView(started);
        setSharing(true);
      } catch (problem) {
        capture.current = null;
        recorders.forEach(item => item.finish());
        stopStreams(streams);
        throw problem;
      }
    });
  }

  function choose(index, option) {
    const next = { ...latest.current, [index]: option };
    latest.current = next;
    setAnswers(next);
    saving.current = saving.current.then(async () => {
      try {
        await api(path + "/answers", { method: "PUT", body: { answers: next } });
      } catch (problem) {
        setError("Answer could not be saved. " + problem.message);
      }
    });
  }

  function submit() {
    action.run(async () => {
      await saving.current;
      await api(path + "/submit", { method: "POST", body: { answers: latest.current } });
      const uploads = endCapture(capture);
      setView({ ...exam, submitted: true });
      await uploads;
    });
  }

  const remaining = deadline ? Math.max(0, Math.ceil((Date.parse(deadline) - clock) / 1000)) : null;
  return <>
    <header className="crm-heading"><h1>Job exam</h1><Link to={"/candidate/applications/" + id}>Application details</Link></header>
    <section className="crm-panel ats-screening">
      <Feedback notice={action.notice} />
      {source.loading && <LoadingState message="Loading exam..." compact />}
      {source.error && <ErrorState title="Unable to load exam" message={source.error.message} compact />}
      {error && <p role="alert">{error}</p>}
      {finished && <p role="status">Exam submitted. HR will review your saved answers and available recordings.</p>}
      {exam && !finished && <>
        {remaining !== null && <p>Time remaining <strong>{Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}</strong></p>}
        {sharing ? <>
          <p role="status">Screen and webcam recording active.</p>
          {document.fullscreenEnabled && <button className="crm-secondary" onClick={() => {
            document.documentElement.requestFullscreen().catch(() => setError("Full screen was unavailable."));
          }}>Enter full screen</button>}
          {exam.questions.map((question, index) => <fieldset disabled={action.busy} key={index}>
            <legend>{index + 1}. {question.prompt}</legend>
            {question.options.map((option, position) => <label key={position} className="ats-screening-option">
              <input type="radio" name={"answer-" + index} checked={answers[index] === position}
                onChange={() => choose(index, position)} /> {option}
            </label>)}
          </fieldset>)}
          <button className="crm-button" disabled={action.busy} onClick={submit}>Submit exam</button>
        </> : <>
          <p>{exam.disclosure}</p>
          <p>Duration {exam.durationMinutes} minutes. Microphone audio is off.</p>
          <label className="ats-screening-option"><input type="checkbox" checked={consent}
            onChange={event => setConsent(event.target.checked)} /> I consent to screen and webcam recording for this exam.</label>
          <button className="crm-button" disabled={action.busy || !consent} onClick={start}>{deadline ? "Resume sharing" : "Share screen and start exam"}</button>
        </>}
      </>}
    </section>
  </>;
}
