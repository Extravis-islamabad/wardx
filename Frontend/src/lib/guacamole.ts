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
export type GuacClient = GuacamoleTypes.Client;
export type GuacDisplay = GuacamoleTypes.Display;
export type GuacRecording = GuacamoleTypes.SessionRecording;
