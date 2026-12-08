import { afterEach, describe, expect, it, vi } from "vitest";

import { readImagePixels } from "../src/image";

function fakeCanvas(context: unknown): void {
  const create = document.createElement.bind(document);
  vi.spyOn(document, "createElement").mockImplementation((name: string) => {
    const element = create(name);
    if (name === "canvas") {
      (element as HTMLCanvasElement).getContext = (() => context) as never;
    }
    return element;
  });
}

describe("readImagePixels", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("scales the image to 16x16 pixels", async () => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:image");
    const revoke = vi.spyOn(URL, "revokeObjectURL").mockReturnValue();
    vi.spyOn(HTMLImageElement.prototype, "decode").mockResolvedValue();
    const data = new Uint8ClampedArray(16 * 16 * 4);
    const context = {
      drawImage: vi.fn(),
      getImageData: vi.fn(() => ({ data })),
    };
    fakeCanvas(context);

    await expect(readImagePixels(new Blob(["png"]))).resolves.toBe(data);

    expect(context.drawImage).toHaveBeenCalledWith(expect.any(HTMLImageElement), 0, 0, 16, 16);
    expect(context.getImageData).toHaveBeenCalledWith(0, 0, 16, 16);
    expect(revoke).toHaveBeenCalledWith("blob:image");
  });

  it("fails without a canvas, and frees the image", async () => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:image");
    const revoke = vi.spyOn(URL, "revokeObjectURL").mockReturnValue();
    vi.spyOn(HTMLImageElement.prototype, "decode").mockResolvedValue();
    fakeCanvas(null);

    await expect(readImagePixels(new Blob(["png"]))).rejects.toThrow("no canvas");
    expect(revoke).toHaveBeenCalledWith("blob:image");
  });
});
