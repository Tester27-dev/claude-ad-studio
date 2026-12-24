import { Composition } from "remotion";
import { AdVideo } from "./AdVideo";

export const Root: React.FC = () => (
  <Composition
    id="AdVideo"
    component={AdVideo}
    durationInFrames={300}
    fps={30}
    width={1080}
    height={1920}
  />
);
