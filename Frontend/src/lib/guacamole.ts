/**
 * Apache Guacamole's browser library: draws a remote desktop from the instruction stream.
 * The package has one default export; its published types only describe named ones.
 */
import library from 'guacamole-common-js';
import type * as GuacamoleTypes from 'guacamole-common-js';

export const Guacamole = library as unknown as typeof GuacamoleTypes;
export type GuacClient = GuacamoleTypes.Client;
export type GuacDisplay = GuacamoleTypes.Display;
export type GuacRecording = GuacamoleTypes.SessionRecording;
