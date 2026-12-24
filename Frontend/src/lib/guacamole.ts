/**
 * Apache Guacamole's browser library: draws a remote desktop from the instruction stream.
 * The package has one default export; its published types only describe named ones.
 */
import library from 'guacamole-common-js';
import type * as GuacamoleTypes from 'guacamole-common-js';

interface LayerInstance {
  width: number;
  height: number;
  toCanvas: () => HTMLCanvasElement;
}
type LayerConstructor = (this: LayerInstance, width: number, height: number) => void;

/**
 * A replay copies every layer for its snapshots, and copying one without a size throws, which
 * ends the replay (1.6.0). Real Windows desktops have such layers. The library looks its Layer
 * up when it makes one, so every layer and buffer comes from here.
 */
function allowEmptyLayers(lib: { Layer: LayerConstructor }) {
  const Original = lib.Layer;
  const Layer: LayerConstructor = function (width, height) {
    Original.call(this, width, height);
    const copy = this.toCanvas;
    this.toCanvas = () => (this.width && this.height ? copy() : document.createElement('canvas'));
  };
  lib.Layer = Object.assign(Layer, Original);
}
allowEmptyLayers(library as unknown as { Layer: LayerConstructor });

export const Guacamole = library as unknown as typeof GuacamoleTypes;
/** A `msg` instruction with this code is from an administrator (src/gateway/guac.py). */
const MESSAGE_CODE = 0x504d;
export type GuacClient = GuacamoleTypes.Client;

/** Calls `show` with what administrators write into a session. */
export function onMessage(client: GuacClient, show: (text: string) => void) {
  // In the library since 1.5, not in its published types.
  (client as unknown as { onmsg: (code: number, args: string[]) => boolean }).onmsg = (code, args) => {
    if (code === MESSAGE_CODE) show(args[0] ?? '');
    return false;
  };
}
export type GuacDisplay = GuacamoleTypes.Display;
export type GuacRecording = GuacamoleTypes.SessionRecording;
