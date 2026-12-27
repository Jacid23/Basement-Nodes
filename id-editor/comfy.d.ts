declare module '*scripts/app.js' {
  export const app: {
    registerExtension(ext: object): void
    rootGraph: Graph
    canvas: {graph: Graph; centerOnNode(node: object): void}
    extensionManager?: { workflow?: {
      activeWorkflow?: { filename?: string; path?: string }
      syncWorkflows?(): Promise<void>
    }}
    graphToPrompt(): Promise<{ output: import('./copies').Prompt }>
    queuePrompt(position:number, batchCount:number):Promise<boolean|void>
  }
}

interface Graph {
  getNodeById(id: string): object | undefined
  serialize(): any
  events?: EventTarget
}
interface Window {
  LGraphNode: new (title?: string) => {
    graph?: Graph
    isVirtualNode: boolean
    serialize_widgets: boolean
    setSize(size: number[]): void
    addDOMWidget(name: string, type: string, element: HTMLElement, options: object): {
      computeLayoutSize(...args: unknown[]): object
    }
  }
  LiteGraph: {
    registerNodeType(name: string, cls: object): void
    registered_node_types: Record<string, {title?:string}>
  }
}

declare module '*scripts/api.js' {
  export const api: {apiURL(path: string): string; fetchApi(path: string, options?: RequestInit): Promise<Response>; storeUserData(path: string, data: unknown, options: object): Promise<Response>}
}
