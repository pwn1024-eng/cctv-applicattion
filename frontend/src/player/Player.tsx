import { useEffect, useRef, useState } from 'react';
import { Icon } from '../ui';
import { PlayerController, PlayerInfo } from './PlayerController';

const LABEL: Record<string, string> = { connecting: 'Connecting', live: 'Live', reconnecting: 'Reconnecting', error: 'Unavailable' };

// The last live picture of each camera, kept in memory only (gone on reload or sign-out with the page). A tile that
// opens again (another page of the wall, back from the devices page) shows it behind the loader instead of black.
const lastFrames = new Map<string, string>();
function keepFrame(cameraId: string, video: HTMLVideoElement) {
  if (!video.videoWidth) return;
  try {
    const canvas = document.createElement('canvas');
    canvas.width = Math.min(480, video.videoWidth);
    canvas.height = Math.round((canvas.width * video.videoHeight) / video.videoWidth);
    canvas.getContext('2d')!.drawImage(video, 0, 0, canvas.width, canvas.height);
    lastFrames.set(cameraId, canvas.toDataURL('image/jpeg', 0.6));
  } catch { /* the browser does not let this stream be read */ }
}

export function Player({ cameraId, quality, playbackStart, poster, muted = true, urgent = false }: {
  cameraId: string; quality: string; playbackStart?: string;
  urgent?: boolean;  // opened on purpose (full screen): starts at once instead of waiting its turn behind the wall
  poster?: string;   // a still of this camera to show behind the loader until its stream starts
  muted?: boolean;   // false plays the camera's sound; only after a click, or the browser blocks playback
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [info, setInfo] = useState<PlayerInfo>({ state: 'connecting' });
  // 'live' means connected; the loader stays until a picture is actually on screen.
  const [hasFrame, setHasFrame] = useState(false);

  useEffect(() => {
    const video = videoRef.current!;
    const controller = new PlayerController(video, cameraId, quality,
      (i) => { if (i.state !== 'live') setHasFrame(false); setInfo(i); }, playbackStart, urgent);
    controller.start();
    return () => {
      if (!playbackStart) keepFrame(cameraId, video);
      controller.stop();   // closing the tile releases the upstream camera connection
    };
  }, [cameraId, quality, playbackStart]);
  const still = poster ?? (playbackStart ? undefined : lastFrames.get(cameraId));

  const step = info.state === 'live' ? 'Receiving video' : info.state === 'reconnecting' ? 'Reconnecting'
    : playbackStart ? 'Finding the recording' : 'Connecting to camera';

  return (
    <div className={`player player-${info.state}`}>
      <video ref={videoRef} muted={muted} autoPlay playsInline
        onLoadedData={() => setHasFrame(true)} onPlaying={() => setHasFrame(true)} onEmptied={() => setHasFrame(false)} />
      {(info.state !== 'live' || !hasFrame) && (
        <div className="player-loader">
          {info.state === 'error' ? <Icon name="alert" size={26} /> : (
            <>
              {still && <img className="player-poster" src={still} alt="" />}
              <b className="finder" />
              <svg className="lens" viewBox="0 0 48 48" role="status" aria-label={step}>
                <circle className="lens-track" cx="24" cy="24" r="21" />
                <circle className="lens-arc" cx="24" cy="24" r="21" pathLength={100} />
                <g className="lens-iris">
                  <circle cx="24" cy="24" r="10" />
                  <path d="M26.300 20l5.700 9.900M21.700 20h11.500M19.400 24l5.700-9.900M21.700 28L16 18.100M26.300 28H14.800M28.600 24l-5.700 9.900" />
                </g>
              </svg>
              <span className="loader-step">{step}</span>
            </>
          )}
        </div>
      )}
      <span className={`badge badge-${info.state}`}>
        <i />{playbackStart && info.state === 'live' ? 'Playback' : LABEL[info.state]}
        {info.state === 'live' && info.mode ? ` · ${info.mode === 'webrtc' ? 'WebRTC' : 'HLS'} · ${info.quality}` : ''}
        {info.state === 'live' && info.transcode ? ' · transcoded' : ''}
      </span>
      {info.state !== 'live' && info.message && <div className="player-message">{info.message}</div>}
    </div>
  );
}
