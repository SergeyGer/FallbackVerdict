import studioJson from '../../public/data/studio.json';
import type { StudioData } from '../types';

// Vite resolves the generated fixture at test time. The frontend never bundles
// this import into the application (only the runtime fetch is used).
const studio = studioJson as unknown as StudioData;

export default studio;
