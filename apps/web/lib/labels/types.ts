export type PaperName = "A4" | "Letter" | "Legal" | "A5";
export type Orientation = "portrait" | "landscape";
export type Align = "center" | "start";

export type LabelTemplate = {
  paper: PaperName;
  orientation: Orientation;
  columns: number;
  rows: number;
  stickerWidthMm: number;
  stickerHeightMm: number;
  upperHeightMm: number;
  horizontalAlign: Align;
  verticalAlign: Align;
  marginLeftMm: number;
  marginTopMm: number;
  offsetXMm: number;
  offsetYMm: number;
  fontFamily: string;
  maxFontPt: number;
  lineHeight: number;
  borderMm: number;
  showCollection: boolean;
  showYear: boolean;
  startPosition: number;
};

export type LabelRule = {
  id: string;
  group: "general" | "master" | "under";
  groupName: string;
  code: string;
  displayName: string;
  color: string;
  enabled: boolean;
};

export type LabelItem = {
  itemId: number;
  barcode: string | null;
  callNumber: string | null;
  collectionCode: string | null;
  title: string | null;
  author: string | null;
  isbn: string | null;
  itemTypeId: string | null;
  itemTypeLabel: string | null;
  material: string | null;
  location: string | null;
  publicationYear: number | null;
  homeLibraryId: string | null;
  departmentName: string | null;
};