export type UploadProgress = {
  loaded: number;
  total: number;
  complete: boolean;
};

export function uploadPercent(loaded: number, total: number): number | null {
  if (!Number.isFinite(loaded) || !Number.isFinite(total) || total <= 0) {
    return null;
  }
  const percent = Math.round((loaded / total) * 100);
  if (percent < 0) {
    return 0;
  }
  if (percent > 100) {
    return 100;
  }
  return percent;
}