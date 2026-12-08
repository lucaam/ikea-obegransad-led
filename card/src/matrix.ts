/**
 * The 16x16 matrix: frames, rotation, drawing.
 *
 * The firmware sends its render buffer (one brightness byte per LED). Like
 * its web GUI, the card shows it turned by the rotation of the lamp: display
 * position i shows the LED rotateIndices(rotation)[i] of the buffer, and
 * drawing at a display position sets that LED.
 */

export const SIZE = 16;
export const PIXELS = SIZE * SIZE;
/** Image import: a pixel this dark or darker is lit (the GUI's threshold). */
export const DARK_THRESHOLD = 383;

/** The buffer index of every display position, for 0-3 quarter turns. */
export function rotateIndices(rotation: number): number[] {
  const turns = ((rotation % 4) + 4) % 4;
  let indices = Array.from({ length: PIXELS }, (_, i) => i);
  for (let turn = 0; turn < turns; turn++) {
    const next = [...indices];
    for (let row = 0; row < SIZE / 2; row++) {
      for (let col = row; col < SIZE - row - 1; col++) {
        // The four positions a clockwise quarter turn moves (as the GUI does).
        const a = row * SIZE + col;
        const b = col * SIZE + (SIZE - 1 - row);
        const c = (SIZE - 1 - row) * SIZE + (SIZE - 1 - col);
        const d = (SIZE - 1 - col) * SIZE + row;
        [next[a], next[b]] = [next[b], next[a]];
        [next[a], next[c]] = [next[c], next[a]];
        [next[a], next[d]] = [next[d], next[a]];
      }
    }
    indices = next;
  }
  return indices;
}

/** The frame as displayed: position i shows buffer[indices[i]]. */
export function displayFrame(frame: Uint8Array, rotation: number): Uint8Array {
  const indices = rotateIndices(rotation);
  return Uint8Array.from(indices, (index) => frame[index] ?? 0);
}

/** The buffer index drawn at display column x, row y. */
export function bufferIndex(x: number, y: number, rotation: number): number {
  return rotateIndices(rotation)[y * SIZE + x];
}

/** A frame of the integration (base64 of 256 bytes), null if it is not one. */
export function decodeFrame(text: string): Uint8Array | null {
  let binary: string;
  try {
    binary = atob(text);
  } catch {
    return null;
  }
  if (binary.length !== PIXELS) return null;
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

/** An image of 16x16 RGBA pixels as a screen of the Draw plugin (0/1). */
export function imageToScreen(rgba: ArrayLike<number>): number[] {
  const screen: number[] = [];
  for (let i = 0; i < PIXELS * 4; i += 4) {
    const brightness = (rgba[i] ?? 255) + (rgba[i + 1] ?? 255) + (rgba[i + 2] ?? 255);
    screen.push(brightness <= DARK_THRESHOLD ? 1 : 0);
  }
  return screen;
}
