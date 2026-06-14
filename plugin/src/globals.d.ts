declare const Zotero: any;
declare const Services: any;
declare const Components: any;
declare const IOUtils: any;
declare const PathUtils: any;
declare const _globalThis: any;

interface Window {
  ZoteroPane?: any;
  arguments?: any[];
  openDialog: (...args: any[]) => Window;
}

interface Document {
  createXULElement: (name: string) => Element;
}
