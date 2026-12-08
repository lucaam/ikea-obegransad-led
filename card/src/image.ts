/** Read an image file as 16x16 RGBA pixels (for the Draw plugin's screen). */

import { SIZE } from "./matrix";

export async function readImagePixels(file: Blob): Promise<Uint8ClampedArray> {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = SIZE;
    canvas.height = SIZE;
    const context = canvas.getContext("2d");
    if (context === null) throw new Error("no canvas");
    context.drawImage(image, 0, 0, SIZE, SIZE);
    return context.getImageData(0, 0, SIZE, SIZE).data;
  } finally {
    URL.revokeObjectURL(url);
  }
}
