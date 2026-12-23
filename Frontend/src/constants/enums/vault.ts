/** Personal cuts of the account list (the API's `shelf` values). */
export enum Shelf {
  STARRED = 'starred',
  RECENT = 'recent',
  MOST_OPENED = 'most_opened',
  /** Checked out by you right now. */
  HELD = 'held',
}

export const SHELF_LABEL: Record<Shelf, string> = {
  [Shelf.STARRED]: 'Starred',
  [Shelf.RECENT]: 'Recently opened',
  [Shelf.MOST_OPENED]: 'Opened most',
  [Shelf.HELD]: 'In my hands',
};

/** The vault page's place, kept in the URL so it can be linked and survives a reload. */
export enum VaultParam {
  SHELF = 'shelf',
  FOLDER = 'folder',
}
