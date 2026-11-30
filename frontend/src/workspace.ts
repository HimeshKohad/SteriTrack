export type Workspace = 'loads' | 'review' | 'inventory' | 'admin' | 'transactions'
export type RefreshReporter = (workspace: Workspace, version: number, error?: string) => void
