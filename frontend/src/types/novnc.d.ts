declare module '@novnc/novnc' {
  export default class RFB extends EventTarget {
    constructor(target: HTMLElement, urlOrChannel: string, options?: { shared?: boolean; credentials?: { username?: string; password?: string; target?: string }; wsProtocols?: string[] })
    scaleViewport: boolean; resizeSession: boolean; clipViewport: boolean; qualityLevel: number; compressionLevel: number; viewOnly: boolean; showDotCursor: boolean; background: string
    readonly capabilities: { power: boolean }
    disconnect(): void; sendCredentials(c: { username?: string; password?: string }): void; sendCtrlAltDel(): void; focus(): void; blur(): void
    clipboardPasteFrom(text: string): void; toDataURL(type?: string, quality?: number): string
  }
}
