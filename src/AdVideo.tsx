import "@fontsource-variable/archivo/wdth.css";
import { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  interpolate,
  OffthreadVideo,
  Sequence,
  Series,
  spring,
  staticFile,
  useCurrentFrame,
  useDelayRender,
  useVideoConfig,
} from "remotion";

// Edit the ad copy here. Swap in real specs before using this for a real product.
const COPY = {
  hook: ["Time,", "upgraded."],
  featureTitle: ["Built to think", "with you."],
  features: [
    { title: "Titanium case", body: "Matte black, made for every day" },
    { title: "Sapphire display", body: "A bright glow you can read at a glance" },
    { title: "AI on your wrist", body: "Ask, plan and get reminders hands-free" },
  ],
  ctaTitle: ["Meet your", "next watch."],
  ctaButton: "Pre-order now",
};

const SAPPHIRE = "#3D7BFF";
const ICE = "#BFE3FF";
const TITANIUM = "#C9CDD3";
const INK = "#05070C";
const FONT = "'Archivo Variable', Arial, sans-serif";
const CLAMP = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// Text stays inside the area that Reels, Shorts and TikTok do not cover.
const SAFE_BOX: React.CSSProperties = {
  paddingLeft: 80,
  paddingRight: 80,
  paddingTop: 190,
  paddingBottom: 330,
};

const useEnter = (delay: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping: 200 }, durationInFrames: 22 });
};

const useExit = (length: number) =>
  interpolate(useCurrentFrame(), [length - 8, length], [1, 0], CLAMP);

const Headline: React.FC<{ lines: string[]; size: number }> = ({ lines, size }) => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        fontSize: size,
        fontWeight: 850,
        fontStretch: "112%",
        lineHeight: 0.98,
        letterSpacing: "-0.025em",
      }}
    >
      {lines.map((line, i) => {
        const y = interpolate(frame, [i * 5, i * 5 + 18], [110, 0], {
          ...CLAMP,
          easing: Easing.out(Easing.exp),
        });
        return (
          <div key={line} style={{ overflow: "hidden", paddingBottom: size * 0.12 }}>
            <div
              style={{
                transform: `translateY(${y}%)`,
                backgroundImage: `linear-gradient(175deg, #fff 45%, ${TITANIUM})`,
                WebkitBackgroundClip: "text",
                color: "transparent",
              }}
            >
              {line}
            </div>
          </div>
        );
      })}
    </div>
  );
};

const Hook: React.FC = () => (
  <AbsoluteFill style={{ ...SAFE_BOX, opacity: useExit(105) }}>
    <Headline lines={COPY.hook} size={138} />
  </AbsoluteFill>
);

const FeatureCard: React.FC<{ title: string; body: string; delay: number }> = ({
  title,
  body,
  delay,
}) => {
  const enter = useEnter(delay);
  return (
    <div
      style={{
        opacity: enter,
        transform: `translateX(${(1 - enter) * -90}px)`,
        background: "rgba(8, 12, 24, 0.72)",
        borderLeft: `6px solid ${SAPPHIRE}`,
        borderRadius: "4px 24px 24px 4px",
        padding: "26px 34px",
      }}
    >
      <div style={{ fontSize: 46, fontWeight: 750, fontStretch: "110%" }}>{title}</div>
      <div style={{ fontSize: 33, fontWeight: 420, color: ICE, marginTop: 8 }}>{body}</div>
    </div>
  );
};

const Features: React.FC = () => (
  <AbsoluteFill style={{ ...SAFE_BOX, justifyContent: "space-between", opacity: useExit(105) }}>
    <Headline lines={COPY.featureTitle} size={88} />
    <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
      {COPY.features.map((feature, i) => (
        // Cards land on the beat, 0.5 s apart.
        <FeatureCard key={feature.title} {...feature} delay={15 + i * 15} />
      ))}
    </div>
  </AbsoluteFill>
);

const CallToAction: React.FC = () => {
  const enter = useEnter(16);
  const frame = useCurrentFrame();
  const pulse = 1 + 0.025 * Math.max(0, Math.sin((frame / 15) * Math.PI));
  return (
    <AbsoluteFill style={{ ...SAFE_BOX, justifyContent: "space-between" }}>
      <Headline lines={COPY.ctaTitle} size={120} />
      <div
        style={{
          opacity: enter,
          transform: `translateY(${(1 - enter) * 80}px) scale(${pulse})`,
          alignSelf: "stretch",
          textAlign: "center",
          padding: "42px 0",
          borderRadius: 999,
          fontSize: 56,
          fontWeight: 800,
          fontStretch: "115%",
          background: `linear-gradient(100deg, ${SAPPHIRE}, #1B4FD8)`,
          boxShadow: `0 14px 36px rgba(0, 0, 0, 0.5)`,
        }}
      >
        {COPY.ctaButton}
      </div>
    </AbsoluteFill>
  );
};

// Three separate shots with hard cuts. 105 + 105 + 90 = 300 frames.
const SHOTS = [
  { file: "shot1.mp4", frames: 105 },
  { file: "shot2.mp4", frames: 105 },
  { file: "shot3.mp4", frames: 90 },
];

const Background: React.FC = () => (
  <Series>
    {SHOTS.map((shot) => (
      <Series.Sequence key={shot.file} durationInFrames={shot.frames}>
        <OffthreadVideo
          muted
          src={staticFile(shot.file)}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </Series.Sequence>
    ))}
  </Series>
);

const useArchivo = () => {
  const { delayRender, continueRender, cancelRender } = useDelayRender();
  const [handle] = useState(() => delayRender("Loading Archivo"));
  useEffect(() => {
    document.fonts
      .load("850 100px 'Archivo Variable'")
      .then(() => continueRender(handle))
      .catch((error) => cancelRender(error));
  }, [handle, continueRender, cancelRender]);
};

export const AdVideo: React.FC = () => {
  useArchivo();
  return (
    <AbsoluteFill style={{ backgroundColor: INK, color: "#fff", fontFamily: FONT }}>
      <Background />
      {/* Keeps text readable over any generated footage */}
      <AbsoluteFill
        style={{
          background: `linear-gradient(180deg, ${INK}f2 0%, ${INK}b3 20%, ${INK}00 38%, ${INK}00 55%, ${INK}f2 100%)`,
        }}
      />
      <Sequence durationInFrames={105}>
        <Hook />
      </Sequence>
      <Sequence from={105} durationInFrames={105}>
        <Features />
      </Sequence>
      <Sequence from={210}>
        <CallToAction />
      </Sequence>
      <Audio src={staticFile("bgm.mp3")} />
    </AbsoluteFill>
  );
};
