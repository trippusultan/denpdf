export type InspectReport = {
  encrypted: boolean;
  open: boolean;
  has_forms: boolean;
  has_signatures: boolean;
  fonts: { name: string; embedded: boolean }[];
  page_count: number;
  warnings: string[];
};

export type Version = {
  id: string;
  document_id: string;
  operation: string;
  output_name: string;
  rel_path: string;
  sha256: string;
  page_count: number;
  byte_size: number;
  created_at: string;
  warnings: string[];
};

export type DocumentRecord = {
  id: string;
  original_name: string;
  safe_name: string;
  created_at: string;
  expires_at: string | null;
  page_count: number;
  byte_size: number;
  sha256: string;
  deleted_at: string | null;
  kind: string;
  expired?: boolean;
  original_immutable?: boolean;
  versions?: Version[];
  inspect?: InspectReport;
  warnings?: string[];
  latest_version_id?: string;
  seal?: string;
  sign?: SignState;
};

export type EngineEvent = {
  id: number;
  at: string;
  document_id: string | null;
  version_id: string | null;
  action: string;
  actor: string;
  payload: Record<string, unknown>;
  document_sha256: string | null;
  output_sha256: string | null;
  delivery: string;
};

export type SignState = {
  signers: Signer[];
  fields: SignField[];
};

export type Signer = {
  id: string;
  document_id: string;
  name: string;
  email: string | null;
  token: string;
  invited_at: string;
  consented_at: string | null;
  signed_at: string | null;
};

export type SignField = {
  id: string;
  document_id: string;
  signer_id: string | null;
  page: number;
  x: number;
  y: number;
  w: number;
  h: number;
  label: string | null;
};

export type ReadyInfo = {
  ok: boolean;
  postgres: boolean;
  store: boolean;
  store_path: string;
  libreoffice: boolean;
  tesseract: boolean;
  preview: boolean;
  low_stakes_warning: string;
};

export class EngineError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
    this.name = "EngineError";
  }
}
