export type Layer =
  | 'gloss'
  | 'literal'
  | 'phrase'
  | 'concept'
  | 'lyric'
  | 'metered_lyric'
  | 'parallelism_lyric';

export type DrawerTab = 'concordance' | 'workflow' | 'search' | 'witnesses' | 'source_map' | 'audit' | 'compare';

export interface Token {
  token_id: string;
  surface: string;
  normalized: string;
  transliteration: string | null;
  greek?: string | null;
  greek_strong?: string | null;
  lemma: string | null;
  strong: string | null;
  morph_code?: string | null;
  morph_readable: string | null;
  part_of_speech?: string | null;
  stem?: string | null;
  syntax_role: string | null;
  semantic_role: string | null;
  referent: string | null;
  word_sense: string | null;
  gloss_parts: string[];
  display_gloss: string | null;
  compiler_features: Record<string, unknown>;
  ref: string;
  same_psalm_occurrence_refs?: string[];
  corpus_occurrence_refs?: string[];
  psalms_occurrence_refs?: string[];
  enrichment_sources?: Record<string, { status: string; available_fields: string[]; missing_fields: string[] }>;
  missing_enrichments?: string[];
}

export interface Alignment {
  alignment_id: string;
  unit_id: string;
  layer: Layer;
  source_token_ids: string[];
  target_span_ids: string[];
  alignment_type: string;
  confidence: number;
  notes: string;
  created_by?: string;
  created_via?: string;
}

export interface RenderingSpan {
  span_id: string;
  text: string;
  token_start: number;
  token_end: number;
}

export interface PreservedSourceImage {
  label: string;
  source_id?: string;
  token_ids?: string[];
  note?: string;
}

export interface TranslationBasis {
  basis_type: 'hebrew_to_english' | 'septuagint_greek_to_english';
  source_ids: string[];
  source_language: string;
  source_version: string;
  basis_note: string;
}

export interface SourceAnchor {
  anchor_text: string;
  source_language: string;
  source_text: string;
  token_ids?: string[];
  basis_note: string;
}

export interface ComposerQualityFilter {
  threshold: number;
  candidate_count_before_filter: number;
  surfaceable_candidate_count: number;
  suppressed_candidate_count: number;
  production_ready?: boolean;
  rejection_reason?: string | null;
  fallback_used: boolean;
  seed_match_used?: boolean;
}

export interface Rendering {
  rendering_id: string;
  unit_id: string;
  layer: Layer;
  status: string;
  text: string;
  style_tags: string[];
  target_spans: RenderingSpan[];
  alignment_ids: string[];
  drift_flags: DriftFlag[];
  metrics: Record<string, number>;
  rationale: string;
  variation_basis?: string[];
  preserved_source_images?: PreservedSourceImage[];
  differentiator?: string | null;
  grounding_confidence?: number | null;
  delivery_profile?: string | null;
  source_anchor?: SourceAnchor | null;
  translation_basis?: TranslationBasis | null;
  provenance: { source_ids: string[]; generator: string; translation_basis?: TranslationBasis | null };
  style_goal?: string | null;
  metric_profile?: string | null;
  issue_links?: string[];
  pr_links?: string[];
  review_signoff?: {
    status: string;
    approval_count: number;
    alternate_approval_count: number;
    required_approvals: { alternate?: number; canonical?: number };
    approvers: Array<{ reviewer: string; reviewer_role: string }>;
    alternate_approvers: Array<{ reviewer: string; reviewer_role: string }>;
    reviewer_roles: string[];
    release_required_role: string;
    has_release_signoff: boolean;
    release_signoff: { reviewer?: string; role?: string; timestamp?: string };
    eligible_for_alternate: boolean;
    eligible_for_canonical: boolean;
    publication_ready: boolean;
    latest_decision: string | null;
    updated_at: string | null;
  };
}

export interface ReviewDecision {
  decision_id: string;
  target_id: string;
  reviewer_role: string;
  reviewer: string;
  decision: string;
  notes: string;
  timestamp: string;
}

export interface Unit {
  psalm_id: string;
  unit_id: string;
  ref: string;
  source_hebrew: string;
  source_transliteration: string;
  segmentation_type: string;
  status: string;
  token_ids: string[];
  tokens: Token[];
  alignments: Alignment[];
  renderings: Rendering[];
  review_decisions: ReviewDecision[];
  issue_links: string[];
  pr_links: string[];
  current_layer_state?: {
    latest_layer?: Layer | null;
    locked_layers?: Layer[];
  };
  witnesses: Array<{
    source_id: string;
    versionTitle: string;
    source_version?: string;
    language: string;
    witness_role?: string;
    ref: string;
    source_url: string;
    text: string;
  }>;
  coverage?: {
    uncovered_tokens: string[];
    unaligned_spans: string[];
    unaligned_renderings: string[];
    low_confidence_alignments: string[];
  };
}

export interface Witness {
  source_id: string;
  versionTitle: string;
  source_version?: string;
  language: string;
  witness_role?: string;
  ref: string;
  source_url: string;
  text: string;
  unit_id: string;
  psalm_id: string;
  canonical_ref: string;
  namespace: 'witness';
}

export interface GenerationJob {
  job_id: string;
  unit_id: string;
  layer: Layer;
  status: string;
  input_hash: string;
  model_profile: string;
  prompt_version: string;
  seed: number;
  runtime_metadata: {
    adapter: string;
    completed_at?: string;
    candidate_count: number;
    production_ready?: boolean;
    quality_filter?: ComposerQualityFilter;
    created_rendering_ids: string[];
    downstream_layers: Layer[];
    [key: string]: unknown;
  };
  output: {
    unit_id: string;
    layer: Layer;
    candidates: Array<{
      text: string;
      rationale: string;
      alignment_hints: string[];
      drift_flags: DriftFlag[];
      metrics: Record<string, number>;
      variation_basis: string[];
      preserved_source_images: PreservedSourceImage[];
      differentiator: string;
      grounding_confidence: number;
      translation_basis: TranslationBasis;
      delivery_profile?: string | null;
      source_anchor?: SourceAnchor | null;
    }>;
  } | null;
}

export interface Psalm {
  psalm_id: string;
  title: string;
  unit_ids: string[];
  units: Unit[];
}

/**
 * Slim per-psalm record returned by `GET /psalms`. Used to populate the picker
 * without fetching every unit. For the full payload (including `units`), call
 * `GET /psalms/{psalm_id}` via `usePsalm`.
 */
export interface PsalmSummary {
  psalm_id: string;
  title: string;
  unit_ids: string[];
}

/** One translation of a psalm. The main translation has no id; added ones do. */
export interface PsalmTranslation {
  translation_id: string | null;
  psalm_id: string;
  title: string;
  /** The project the translation is in. */
  collection_id: string;
  created_by?: string;
  created_via?: 'human' | 'import';
  created_at?: string;
}

/**
 * A project: translations gathered across psalms, at most one of each psalm. The built-in
 * default one holds every psalm's main translation until it is moved.
 */
export interface Collection {
  collection_id: string;
  title: string;
  output_text_license?:
    | 'CC0 1.0'
    | 'CC BY 4.0'
    | 'CC BY-SA 4.0'
    | 'All Rights Reserved';
  built_in?: boolean;
  created_by?: string;
  created_at?: string;
  updated_at?: string;
  /** The psalms it has a translation of, in psalm order. */
  members: Array<{ psalm_id: string; translation_id: string | null; title: string }>;
}

/** Codex's answer to which psalm a pasted translation translates. */
export interface PsalmIdentification {
  status: CodexRun['status'];
  error: string | null;
  run_id: string;
  /** Null when the paste translates none of this workspace's psalms. */
  psalm_id: string | null;
  confidence: 'high' | 'medium' | 'low' | null;
  reason: string;
  /** The paste's own title, when it gives one. */
  title: string;
  alternatives: string[];
}

export interface SourceTranslationMapToken {
  token_id: string;
  surface: string;
  transliteration: string | null;
  lemma: string | null;
  gloss: string | null;
  source_role: string | null;
  semantic_role: string | null;
  anchors: string[];
  visible_anchors: string[];
  alignments: Array<{
    alignment_id: string;
    type: string;
    confidence: number;
    target_text: string | null;
    notes: string;
  }>;
  status: 'explicit' | 'lexical_estimate' | 'unmapped';
  fidelity_weight: number;
}

export interface SourceTranslationMapUnit {
  unit_id: string;
  ref: string;
  source_hebrew: string;
  source_transliteration: string | null;
  rendering: {
    rendering_id: string;
    status: string;
    layer: Layer;
    text: string;
    source_kind: 'saved' | 'witness';
    source_label: string;
    witness: Unit['witnesses'][number] | null;
    translation_basis: TranslationBasis | null;
    rationale: string;
  } | null;
  summary: {
    state: 'mapped' | 'untranslated';
    selection_message?: string;
    source_token_count: number;
    explicitly_mapped_tokens: number;
    lexically_visible_tokens: number;
    unmapped_tokens: number;
    structural_coverage: number;
    visible_anchor_coverage: number;
    fidelity_estimate: number | null;
  };
  tokens: SourceTranslationMapToken[];
  creative_liberties: Array<{
    kind: string;
    severity: string;
    token_id: string | null;
    label: string;
    detail: string;
  }>;
}

export interface SourceTranslationMapRepetition {
  lemma: string;
  label: string;
  glosses: string[];
  count: number;
  occurrences: Array<{
    unit_id: string;
    ref: string;
    token_id: string;
    surface: string;
    gloss: string | null;
    anchors: string[];
  }>;
  explicitly_mapped_count: number;
  visible_anchor_count: number;
  preservation: 'structurally_preserved' | 'lexically_visible' | 'partially_visible' | 'not_visible';
}

export interface PsalmSourceTranslationMap {
  psalm_id: string;
  title: string;
  layer: Layer;
  translation_target: {
    kind: 'saved' | 'witness';
    label: string;
    rendering_status: string | null;
    witness_source_id: string | null;
    version_title: string | null;
    read_only: boolean;
  };
  score_basis: string;
  summary: {
    total_units: number;
    translated_units: number;
    total_source_tokens: number;
    explicitly_mapped_tokens: number;
    lexically_visible_tokens: number;
    structural_coverage: number;
    visible_anchor_coverage: number;
    fidelity_estimate: number | null;
  };
  units: SourceTranslationMapUnit[];
  repetitions: SourceTranslationMapRepetition[];
  possible_added_repetitions: Array<{
    word: string;
    count: number;
    label: string;
    detail: string;
  }>;
}

export interface Project {
  project_id: string;
  title: string;
  divine_name_policy: string;
  source_manifests: Array<{
    source_id: string;
    name: string;
    version: string;
    source_language?: string;
    basis_role?: string;
    version_pinned?: boolean;
    license: string;
    upstream_url?: string;
    allowed_for_generation: boolean;
    allowed_for_display: boolean;
    allowed_for_export: boolean;
    notes: string;
  }>;
  style_profiles: Array<{
    style_profile_id: string;
    literalness: number;
    lyric_freedom: number;
    target_syllables: number;
    rhyme_mode: string;
    register: string;
    parallelism_priority: string;
    source_anchor_mode: string;
    metaphor_mode: string;
    imagery_preservation: number;
    idiom_modernity: number;
    emotional_directness: number;
    faith_posture: string;
    divine_name_rendering?: string;
  }>;
  review_policy: {
    canonical_required_approvals: number;
    alternate_required_approvals: number;
    release_required_role: string;
    reviewer_roles: string[];
  };
}

export interface TokenCard extends Token {
  gloss_list: string[];
  nearby_usage_examples: string[];
  copy_reference: string;
  same_psalm: string[];
  same_psalms: string[];
  wider_corpus: string[];
  counts: {
    same_psalm: number;
    same_psalms: number;
    wider_corpus: number;
  };
  concordance_entry: {
    lemma: { value: string | null; match_count: number };
    strong: { value: string | null; match_count: number };
  };
}

export interface ConcordanceResult {
  token_id: string;
  unit_id: string;
  psalm_id: string;
  ref: string;
  surface: string;
  normalized: string;
  transliteration: string | null;
  lemma: string | null;
  strong: string | null;
  morph_code: string | null;
  morph_readable: string | null;
  part_of_speech: string | null;
  stem: string | null;
  syntax_role: string | null;
  semantic_role: string | null;
  referent: string | null;
  word_sense: string | null;
  gloss_parts: string[];
  display_gloss: string | null;
  compiler_features: Record<string, unknown>;
  occurrence_index: number;
  gloss_list: string[];
  query_field: string;
}

export interface PinnedLexicalCardState {
  token_id: string | null;
  updated_at: string | null;
  token: TokenCard | null;
}

export interface ComposerSuggestionChunk {
  chunk_id: string;
  quality_filter?: ComposerQualityFilter;
  candidates: Array<{
    text: string;
    rationale: string;
    alignment_hints: string[];
    drift_flags: string[];
    metrics: Record<string, unknown>;
    variation_basis: string[];
    preserved_source_images: PreservedSourceImage[];
    differentiator: string;
    grounding_confidence: number;
    translation_basis: TranslationBasis;
    delivery_profile: string;
    source_anchor: SourceAnchor;
  }>;
}

export interface ComposerSuggestionResponse {
  unit_id: string;
  stage: 'phrase' | 'concept' | 'lyric';
  available: boolean;
  status?: 'production_ready' | 'rejected' | 'unavailable' | string;
  chunks: ComposerSuggestionChunk[];
}

export interface OpenConcerns {
  uncovered_tokens: Array<{ unit_id: string; token_id: string }>;
  unaligned_spans: Array<{ unit_id: string; rendering_id: string | null; span_id: string }>;
  open_drift_flags: Array<{ unit_id: string; rendering_id: string; status?: string; flag: DriftFlag }>;
  provenance_gaps: Array<{ unit_id: string; rendering_id: string; status?: string }>;
  low_confidence_alignments: Array<{ unit_id: string; alignment_id: string }>;
}

export interface DriftFlag {
  code: string;
  severity: 'low' | 'medium' | 'high';
  confidence: number;
  message: string;
}

export interface SearchResult {
  kind: string;
  namespace: 'canonical' | 'witness';
  scope: string;
  label: string;
  snippet: string;
  unit_id: string;
  psalm_id: string;
  ref: string;
  token_id?: string;
  rendering_id?: string;
  audit_id?: string;
  decision_id?: string;
  status?: string;
  layer?: string;
  source_id?: string;
  versionTitle?: string;
  language?: string;
  source_url?: string;
  witness_ref?: string;
}

export interface RenderingComparison {
  unit_id: string;
  left: Rendering;
  right: Rendering;
  comparison: {
    same_layer: boolean;
    left_is_canonical: boolean;
    right_is_canonical: boolean;
  };
}

export interface CloudNode {
  node_id: string;
  label: string;
  kind: 'phrase' | 'concept';
  psalm_id: string;
  source_text: string;
  weight: number;
  support_count: number;
  unit_ids: string[];
  concept_ids: string[];
}

export interface RetrievalExplanation {
  matched_concept_ids: string[];
  matched_phrase: string | null;
  vector_score: number;
  phrase_concept_overlap: number;
  literal_priority: number;
  approval_priority: number;
  scope_bonus: number;
  final_score: number;
}

export interface RetrievalHit {
  hit_id: string;
  unit_id: string;
  psalm_id: string;
  ref: string;
  label: string;
  layer: string;
  status: string;
  source_type: 'rendering' | 'phrase';
  rendering_id?: string;
  scope: 'same_psalm' | 'cross_psalm';
  explanation: RetrievalExplanation;
}

export interface VisualFlowUnit {
  unit_id: string;
  ref: string;
  source_hebrew: string;
  tokens: Token[];
  concept_ids: string[];
  default_rendering: Rendering | null;
  supporting_nodes: CloudNode[];
}

export type LyricCorrelationKind =
  | 'close_anchor'
  | 'interpretive_shift'
  | 'added_reframed'
  | 'added_repetition'
  | 'omitted_detail';

export interface PsalmLyricCorrelationRow {
  row_id: string;
  ref: string;
  section_label: string;
  source_unit_ids: string[];
  source_refs: string[];
  source_hebrew: string;
  source_close_english: string;
  source_english_label: string;
  source_scaffold_text: string;
  arrangement_label: string;
  lyric_text: string;
  lyric_status: string;
  lyric_layer: Layer | string | null;
  relationship_kind: LyricCorrelationKind;
  relationship_label: string;
  relationship_note: string;
  overlap_score: number;
}

export interface PsalmVisualFlow {
  psalm_id: string;
  title: string;
  retrieval_status: string;
  embedding_model: string;
  embedding_version: string;
  units: VisualFlowUnit[];
  cloud_nodes: CloudNode[];
  correlation_rows: PsalmLyricCorrelationRow[];
  correlation_summary: {
    row_count: number;
    mapped_row_count: number;
    source_only_row_count: number;
    relationship_counts: Record<LyricCorrelationKind | string, number>;
  };
}

export interface PsalmCloudResponse {
  psalm_id: string;
  scope: string;
  retrieval_status: string;
  embedding_model: string;
  embedding_version: string;
  nodes: CloudNode[];
}

export interface RetrievalResponse {
  psalm_id: string;
  node: CloudNode;
  scope: string;
  include_cross_psalm: boolean;
  retrieval_status: string;
  hits: RetrievalHit[];
}

export interface ConcordanceRow {
  token_id: string;
  unit_id: string;
  ref: string;
  surface: string;
  normalized: string;
  lemma: string | null;
  strong: string | null;
  morph_code: string | null;
  stem: string | null;
  syntax_role: string | null;
}

export interface AssistantActionDefinition {
  action_id: string;
  label: string;
  description: string;
  kind: 'read' | 'write' | 'client';
  requires_confirmation: boolean;
  input_schema: Record<string, unknown>;
  result_schema?: Record<string, unknown>;
  required_fields: string[];
}

export interface AssistantActionPreview {
  action_id: string;
  kind: 'write';
  summary: string;
  input: Record<string, unknown>;
  input_preview: string;
  confirmation_token: string;
  expires_at: string;
}

export interface AssistantToolResult {
  action_id: string;
  kind?: 'read' | 'write' | 'client';
  summary?: string;
  result?: unknown;
  error?: string;
}

export interface AssistantClientAction {
  action_id: string;
  kind: 'client';
  summary: string;
  payload: Record<string, unknown>;
}

export interface AssistantMessage {
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  speakable_text?: string;
  tool_results?: AssistantToolResult[];
  pending_actions?: AssistantActionPreview[];
  client_actions?: AssistantClientAction[];
}

export interface AssistantSession {
  session_id: string;
  created_at: string;
  messages: AssistantMessage[];
}

export interface AssistantMessageResponse {
  session_id: string;
  message: AssistantMessage;
}

export interface AssistantExecuteResponse {
  action_id: string;
  kind: 'read' | 'write' | 'client';
  summary: string;
  result: unknown;
}

export interface AssistantSettings {
  assistant: {
    model_profile_id: string | null;
  };
  openai: {
    base_url: string;
    api_key: string;
    has_api_key: boolean;
    whisper_model: string;
  };
  voice: {
    output_enabled: boolean;
    output_provider: string | null;
    output_voice: string | null;
  };
  providers: {
    speech_to_text: {
      provider: string;
      available: boolean;
      auth_mode: 'api_key' | 'oauth_link';
      auth_status: 'configured' | 'not_configured' | 'unsupported';
      account_link_available: boolean;
    };
    voice_output: {
      available: boolean;
      enabled: boolean;
      provider: string | null;
      voice: string | null;
    };
  };
}

export interface SpeechTranscriptionResponse {
  text: string;
  provider: string;
  model: string;
  filename: string;
}

export type AccuracyRating =
  | 'literal'
  | 'very_close'
  | 'close'
  | 'adapted'
  | 'interpretive'
  | 'omission'
  /** The only value asserting the absence of a source relationship. */
  | 'no_source_basis';

export type WordNoteVerdict =
  | 'standard'
  | 'defensible'
  | 'expansion'
  | 'narrowing'
  | 'nonstandard'
  | 'unsupported'
  | 'omitted';

export interface WordNote {
  token_ids: string[];
  transliteration: string;
  lexical_gloss: string;
  rendered_as: string;
  verdict: WordNoteVerdict;
  note: string;
}

export interface NonSourceMaterial {
  text: string;
  kind: 'meter' | 'instrumentation' | 'vocal_assignment' | 'section_label' | 'dynamics' | 'other';
  note: string;
}

export type ComparisonStatus =
  | 'draft'
  | 'proposed'
  | 'reviewed'
  | 'accepted_as_alternate'
  | 'canonical'
  | 'rejected'
  | 'superseded';

/** How a piece of work was produced. Surfaced as a provenance badge. */
export type CreatedVia = 'human' | 'codex' | 'local_model' | 'deterministic';

export interface ComparisonAssessment {
  comparison_id: string;
  psalm_id: string;
  unit_id: string;
  mt_reference: string;
  display_reference: string;
  hebrew_text: string;
  literal_rendering_id: string | null;
  english_rendering_id: string | null;
  accuracy_rating: AccuracyRating | null;
  accuracy_note: string;
  creative_liberties_note: string;
  status: ComparisonStatus;
  created_by: string;
  created_via: CreatedVia;
  generator_provider: string | null;
  generation_run_id: string | null;
  reviewer_id: string | null;
  reviewed_at: string | null;
  revision_of: string | null;
  audit_ids: string[];
}

/**
 * One Hebrew word with everything the corpus knows about it. Empty fields are
 * omitted server-side, so absence means "not recorded" rather than "null".
 */
export interface StudyToken {
  token_id: string;
  surface: string;
  transliteration?: string;
  lemma?: string;
  strong?: string;
  morph_readable?: string;
  part_of_speech?: string;
  stem?: string;
  display_gloss?: string;
  gloss_parts?: string[];
  word_sense?: string;
  semantic_role?: string;
  syntax_role?: string;
  referent?: string;
  greek?: string;
  greek_strong?: string;
  ref?: string;
  occurrence_count: number;
  occurrence_refs: string[];
  /** Present only on words the analysis pass commented on. */
  note?: WordNote;
}

/** Another verse where a word's lemma occurs, with the word marked in its context. */
export interface OccurrenceContext {
  ref: string;
  display_reference: string;
  psalm_title: string;
  unit_ids: string[];
  tokens: Array<{ token_id: string; surface: string; gloss?: string | null; match: boolean }>;
  matches: Array<Omit<StudyToken, 'occurrence_count' | 'occurrence_refs' | 'note'>>;
  literal_text: string | null;
  english_layer: string;
  english_text: string | null;
}

export interface ComparisonTableRow {
  mt_reference: string;
  display_reference: string;
  unit_ids: string[];
  hebrew_text: string;
  tokens: StudyToken[];
  literal_text: string | null;
  literal_rendering_ids: string[];
  /** Status of the rendering shown, so an edit knows whether it may change it in place. */
  literal_status: string | null;
  /** Which Hebrew tokens each part of the literal renders, where Codex said. */
  literal_links?: RenderingLink[];
  english_text: string | null;
  english_rendering_ids: string[];
  english_status: string | null;
  /** Whether the English was made under the guidance saved now; null when not recorded. */
  english_guidance: 'current' | 'changed' | null;
  accuracy_rating: AccuracyRating | null;
  accuracy_note: string;
  creative_liberties_note: string;
  assessment_status: ComparisonStatus | null;
  created_via: CreatedVia | null;
  generator_provider: string | null;
  comparison_id: string | null;
  incomplete: boolean;
  literal_backbone: string[];
  non_source_material: NonSourceMaterial[];
  /** True when the audited rendering text has changed since this analysis ran. */
  stale: boolean;
  verse_notes: VerseNote[];
  /** Choices offered for words in this verse, for the psalm-wide word summary. */
  word_choices: WordSuggestions[];
  /** A rebuild waiting for the reviewer; its text is not shown in the row yet. */
  pending_rebuild: Rebuild | null;
}

export interface PsalmAnalysisSection {
  title: string;
  first_verse: number;
  last_verse: number;
  theme: string;
  arc_note: string;
}

export interface StructuralSeam {
  after_verse: number;
  marker: string;
  /** Whether an arrangement section ends here: a structural-fidelity signal. */
  aligns_with_section: boolean;
}

/** An existing translation the English resembles, as the psalm analysis judged it. */
export interface SimilarTranslation {
  translation: string;
  /** supplied: compared with its text; recalled: from Codex's own knowledge, unchecked. */
  basis: 'supplied' | 'recalled';
  closeness: 'reproduces' | 'adapts' | 'echoes';
  evidence: string;
}

export interface PsalmAnalysis {
  psalm_analysis_id: string;
  psalm_id: string;
  summary: string;
  sections: PsalmAnalysisSection[];
  structural_seams: StructuralSeam[];
  guardrails: { heading_attribution: string; cultic_setting: string };
  epistemics: {
    known_from_text: Array<{ claim: string; basis: string }>;
    not_known_from_text: Array<{ claim: string; why_not: string }>;
  };
  non_source_material: NonSourceMaterial[];
  method: string;
  citations: string[];
  /** Absent from analyses made before the auditor compared translations. */
  similar_translations?: SimilarTranslation[];
  source_fingerprint: string | null;
  status: string;
  created_by: string;
  created_via: CreatedVia;
  generator_provider: string | null;
  generation_run_id: string | null;
  prompt_template_version: string;
  created_at: string;
  revision_of: string | null;
  audit_ids: string[];
}

/** Masoretic, Septuagint and Vulgate numbers, from the committed table. */
export interface CanonicalNumbering {
  mt: number;
  septuagint: number[];
  vulgate: number[];
}

/** Hebrew tokens and the words of a rendering that render them. */
export interface RenderingLink {
  token_ids: string[];
  text: string;
}

export interface ComparisonTable {
  psalm_id: string;
  translation_id: string | null;
  title: string;
  literal_layer: string;
  english_layer: string;
  canonical_numbering: CanonicalNumbering | null;
  analysis: PsalmAnalysis | null;
  rows: ComparisonTableRow[];
}

export interface VerseAnalysisResult {
  unit_id: string;
  status: CodexRun['status'];
  run_id: string | null;
  assessment: ComparisonAssessment | null;
  skipped: boolean;
  error: string | null;
}

export interface PsalmAnalysisResult {
  psalm_id: string;
  status: CodexRun['status'];
  run_id: string | null;
  analysis: PsalmAnalysis | null;
  skipped: boolean;
  error: string | null;
}

export type CodexStatusValue =
  | 'not_installed'
  | 'available'
  | 'connecting'
  | 'ready'
  | 'not_signed_in'
  | 'busy'
  | 'error';

/** Local Codex provider status. Never carries credentials. */
export interface CodexStatus {
  provider: string;
  status: CodexStatusValue;
  detail: string;
  local_only: boolean;
  auth_mode?: string | null;
  plan_type?: string | null;
  /** The codex program in use or found, for troubleshooting; null when none was found. */
  executable?: string | null;
  /** How it was found: set in the workbench, this server's PATH, the current system PATH, or an install folder. */
  executable_source?: 'configured' | 'path' | 'system_path' | 'known_location' | null;
  /** The path set in the workbench, if any. */
  configured_executable?: string | null;
  /** Why the path set in the workbench was not used. */
  configured_problem?: string | null;
  /** Every place looked for codex, in order. */
  searched?: string[];
  /** `codex --version`, returned when a path is set. */
  version?: string | null;
}

export interface CodexSession {
  session_id: string;
  thread_id: string;
  current_turn_id: string | null;
  model: string;
  provider: string;
  provider_version: string;
  purpose: string;
  psalm_id: string | null;
  translation_id: string | null;
  unit_id: string | null;
  layer: string;
  prompt_template_version: string;
  started_at: string;
  completed_at: string | null;
  status: string;
}

export interface CodexRun {
  run_id: string;
  session_id: string;
  thread_id: string;
  turn_id: string | null;
  unit_id: string;
  layer: string;
  provider: string;
  model: string;
  prompt_template_version: string;
  started_at: string;
  completed_at: string | null;
  status: 'running' | 'completed' | 'failed' | 'cancelled' | 'invalid_output';
  events: unknown[];
  denied_events: Array<{ method: string; params?: unknown }>;
  validation: Array<{ path: string; message: string }> | null;
  payload: unknown;
  error: string | null;
}

export interface CodexRunEvents {
  run_id: string;
  status: CodexRun['status'];
  events: unknown[];
  denied_events: Array<{ method: string; params?: unknown }>;
  validation: Array<{ path: string; message: string }> | null;
  error: string | null;
}

export interface TranslationGuidance {
  psalm_id: string;
  translation_id: string | null;
  translation_guidance: string;
}

/** One answer a translator could give to a briefing question, and who gives it. */
export interface BriefingOption {
  /** Worded as an instruction the translator could adopt into the guidance. */
  choice: string;
  held_by: string;
  /** What it gains and loses in English. */
  effect: string;
}

export interface BriefingQuestion {
  topic: string;
  /** Masoretic verse numbers; empty when the question runs through the psalm. */
  verses: number[];
  question: string;
  /** Why it is open: the Hebrew, the evidence, where readings divide. */
  background: string;
  options: BriefingOption[];
}

export interface BriefingAnnotation {
  briefing_run_id: string;
  question_index: number;
  answer: string;
  notes: string;
  question?: BriefingQuestion;
}

export interface TranslationChoiceTarget {
  kind: 'rendering' | 'arrangement_line';
  id: string;
  arrangement_id?: string;
  unit_id?: string;
  translation_id?: string | null;
  shared?: boolean;
  layer: string;
  text: string;
  context_text: string;
  revision: { version: 1; algorithm: 'sha256'; value: string };
}

export interface TranslationChoice {
  version: 1;
  targets: TranslationChoiceTarget[];
  decision: string;
  rationale: string;
  context_status: 'not_established' | 'provided_by_translator';
  context_note: string;
  supersedes_audit_id: string | null;
}

export interface IntentionalTranslationChoice {
  audit_id: string;
  created_at: string;
  created_by: string;
  summary: string;
  kind: 'intentional_choice';
  choice: TranslationChoice;
  target_state: 'current' | 'changed' | 'missing';
  superseded_by_audit_id: string | null;
  counts_for_publication: false;
}

export interface TranslationChoicesView {
  psalm_id: string;
  translation_id: string | null;
  targets: TranslationChoiceTarget[];
  choices: IntentionalTranslationChoice[];
}

export interface RecordTranslationChoice {
  translation_id: string | null;
  targets: Array<{
    kind: TranslationChoiceTarget['kind'];
    id: string;
    arrangement_id?: string;
    expected_revision: string;
  }>;
  decision: string;
  rationale: string;
  context_status: TranslationChoice['context_status'];
  context_note: string;
  created_by: string;
  supersedes_audit_id?: string | null;
}

export interface TranslationContextEvent {
  audit_id: string;
  created_at: string;
  created_by: string;
  summary: string;
  kind: 'briefing' | 'guidance' | 'briefing_decision' | 'briefing_inference' | 'intentional_choice';
  guidance?: string;
  choice?: TranslationChoice;
  target_state?: IntentionalTranslationChoice['target_state'];
  superseded_by_audit_id?: string | null;
  counts_for_publication?: false;
  previous_guidance?: string;
  briefing?: PsalmBriefing | null;
  annotations?: BriefingAnnotation[];
  inferences?: {
    briefing_run_id: string;
    source_hash: string;
    items: Array<{
      question_index: number;
      topic: string;
      answer: string | null;
      confidence: 'high' | 'medium' | 'unresolved';
      evidence: string;
      rationale: string;
    }>;
  };
}

export interface BriefingGreekSources {
  generation_available?: boolean;
  available: boolean;
  /** Owner-approved unreleased text on a proposed verse map; never a release. */
  preview?: boolean;
  lexical_preview?: boolean;
  lexical_message?: string;
  message?: string;
  study_snapshot_id?: string;
  policy_revision_id?: string;
  edition_id?: string;
  text_revision_id?: string;
  source_attribution?: Array<{ attribution: string; license: string }>;
  by_mt_unit: Record<string, {
    relations: string[];
    units: Array<{
      unit_id: string;
      ref: string;
      source_greek: string;
      literal_text: string;
      partial: boolean;
      tokens: Array<{
        token_id: string; surface: string; gloss: string | null;
        lookup_status?: 'matched' | 'possible_variant' | 'related_entry' | 'mark_variant' | 'unresolved';
        analyses?: Array<{ lemma: string; status: string; scheme: string; raw_tag: string; lookup_note?: string;
          features: Record<string, string | null> }>;
        dictionary_entries?: Array<{ entry_id: string; headword: string; gloss: string;
          attribution: { required_attribution: string; license: string } }>;
      }>;
    }>;
  }>;
}

export interface BriefingView {
  briefing: PsalmBriefing | null;
  history: TranslationContextEvent[];
  greek_sources: BriefingGreekSources;
}

/** Background and open questions for the translator, prepared by Codex before translating. */
export interface PsalmBriefing {
  psalm_id: string;
  translation_id: string | null;
  background: {
    authorship: string;
    setting: string;
    form: string;
    themes: string;
    reception: string;
  };
  questions: BriefingQuestion[];
  run_id: string;
  created_at: string | null;
  /** The guidance it was made under; questions that guidance settled were left out. */
  guidance: string;
  template_version: string;
}

export interface BriefingResult {
  psalm_id: string;
  translation_id: string | null;
  status: CodexRun['status'];
  error: string | null;
  run_id: string;
  /** The new briefing, or the earlier one when this run failed. */
  briefing: PsalmBriefing | null;
}

export interface PassageFillResult {
  psalm_id: string;
  status: CodexRun['status'];
  run_ids: string[];
  rendering_ids: string[];
  /** Units the reply left out; the rest of the passage was still saved. */
  failed_units: Array<{ unit_id: string; error: string }>;
  error: string | null;
}

/** A reviewer's note on a verse; instructions steer the next rebuild. */
export interface VerseNote {
  note_id: string;
  text: string;
  applies_to: 'literal' | 'english' | 'both';
  kind: 'instruction' | 'comment';
  status: 'open' | 'addressed';
  quote?: string;
  token_ids?: string[];
  addressed_in?: string;
  created_at: string;
  created_by: string;
  updated_at?: string;
}

/** The held audit of a rebuild's text; same shape as a verse analysis. */
export interface RebuildAnalysis {
  accuracy_rating: AccuracyRating;
  accuracy_note: string;
  creative_liberties_note: string;
  word_notes: WordNote[];
  run_id: string;
  created_at?: string;
}

/** A retranslation of a verse with its notes, with before and after text per layer. */
export interface Rebuild {
  rebuild_id: string;
  status: 'pending' | 'accepted' | 'discarded';
  english_layer: string;
  note_ids: string[];
  rendering_ids: Record<string, string>;
  note_responses: Array<{ note_id: string; response: string }>;
  analysis: RebuildAnalysis | null;
  created_at: string;
  decided_at?: string;
  texts: Record<
    string,
    { previous: string | null; rebuilt: string | null; replaces_current: boolean }
  >;
}

export interface RebuildResult {
  unit_id: string;
  status: CodexRun['status'];
  run_ids: string[];
  rebuild: Rebuild | null;
  error: string | null;
}

export interface RebuildAnalysisResult {
  unit_id: string;
  rebuild_id: string;
  status: CodexRun['status'];
  run_id: string | null;
  analysis: RebuildAnalysis | null;
  error: string | null;
}

export interface WordSuggestion {
  text: string;
  sense: string;
  rationale: string;
  /** How the choice sits under the psalm guidance, e.g. syllables and stress for a meter. */
  fit?: string;
  /** The verse line as it would read with this choice. */
  line?: string;
  /** Kept from an earlier list the latest one left out; its fit may be stale. */
  earlier?: boolean;
}

export interface WordSuggestions {
  unit_id: string;
  token_ids: string[];
  layer: string;
  translation_id?: string | null;
  suggestions: WordSuggestion[];
  status?: CodexRun['status'];
  error?: string | null;
  /** The psalm guidance the choices were made under. */
  guidance?: string;
  /** True when the psalm guidance has changed since, or an older prompt made the list. */
  outdated?: boolean;
  /** Why: 'guidance' changed, or an older 'prompt' offered a narrower range. */
  outdated_reason?: 'guidance' | 'prompt' | null;
}

export interface VerseHistory {
  translation_history?: TranslationContextEvent[];
  translation_contexts?: Array<{
    rendering_id: string;
    layer: string;
    created_at: string;
    complete: boolean;
    context: {
      guidance: string;
      briefing?: PsalmBriefing | null;
      annotations?: BriefingAnnotation[];
      history_ids: string[];
    };
  }>;
  unit_id: string;
  events: Array<{
    audit_id: string;
    created_at: string;
    created_by: string;
    summary: string;
    rationale: string;
    entity_type: string;
    entity_id: string;
  }>;
  rebuilds: Rebuild[];
  notes: VerseNote[];
}

export interface CodexModel {
  id?: string;
  model?: string;
  displayName?: string;
  [key: string]: unknown;
}

/* ---- Song settings: sections free of verse boundaries ---- */

export type LineLiberty = 'tracks' | 'compressed' | 'expanded' | 'reordered' | 'added';
export type LibertyKind = LineLiberty | 'repeated' | 'dropped';
export type SectionKind = 'verse' | 'chorus' | 'refrain' | 'bridge' | 'intro' | 'outro' | 'other';

export interface LineAnchor {
  unit_id: string;
  token_ids: string[];
}

export interface Approval {
  reviewer: string;
  reviewer_role: string;
  note: string;
  created_at: string;
}

export interface ArrangementLine {
  line_id: string;
  text: string;
  anchors: LineAnchor[];
  liberty: LineLiberty;
  rationale: string;
  approvals: Approval[];
  /** Each rewording of the line, oldest first: the old words, the new, and why. */
  revisions?: LineRevision[];
}

export interface ArrangementSection {
  section_id: string;
  kind: SectionKind;
  label: string;
  /** A repeat sings that section's lines again, then its own lines for that time only. */
  repeat_of: string | null;
  lines: ArrangementLine[];
}

export interface Arrangement {
  arrangement_id: string;
  psalm_id: string;
  translation_id?: string | null;
  title: string;
  layer: string;
  status: 'draft' | 'proposed' | 'accepted' | 'superseded';
  guidance: string;
  sections: ArrangementSection[];
  omissions: Array<{ unit_id: string; token_ids: string[]; rationale: string; approvals: Approval[] }>;
  created_by: string;
  created_via: 'human' | 'codex' | 'import';
  generation_run_id: string | null;
  prompt_template_version: string | null;
  created_at: string;
  updated_at: string;
  audit_ids: string[];
  /** Music services' copyright flags on the lyrics, oldest first. */
  lyric_flags?: LyricFlag[];
}

export interface SungLine {
  position: number;
  section_id: string;
  section_label: string;
  kind: SectionKind;
  written_in: string;
  /** How often the written section has been sung so far: 2 on the chorus's second time. */
  time: number;
  repeat: boolean;
  variation: boolean;
  line: ArrangementLine;
}

export interface CoverageToken {
  token_id: string;
  surface: string;
  gloss: string;
  count: number;
}

export interface CoverageUnit {
  unit_id: string;
  ref: string;
  tokens: CoverageToken[];
}

export interface Liberty {
  key: string;
  kind: LibertyKind;
  line_id?: string;
  section_id?: string;
  unit_id?: string;
  ref?: string;
  token_ids?: string[];
  label: string;
  text: string;
  hebrew: string;
  rationale: string;
  required: number;
  approvals: Approval[];
  settled: boolean;
}

export interface SourceChoice {
  /** Explicit saved Hebrew token → English hints within this recorded Greek-choice line. */
  hebrew_phrases?: Array<{ start: number; end: number; text: string; token_ids: string[] }>;
  choice_id: string;
  line_id: string;
  unit_id: string;
  mt_reference: string;
  greek_reference: string;
  edition_id: string;
  text_revision_id: string;
  source_version: string;
  rendering_id: string;
  text: string;
  rationale: string;
  decisions: BriefingAnnotation[];
  decision_scope: 'verse_translation';
  status: 'proposed';
}

/** GET …/arrangements/{id}/sources: read apart from the setting, which must not wait for it. */
export interface ArrangementSources {
  source_choices: SourceChoice[];
  greek_sources: BriefingGreekSources;
}

export interface ArrangementView {
  /** Merged in from ArrangementSources once it arrives. */
  source_choices?: SourceChoice[];
  /** Current permitted Greek evidence, keyed by explicit edition-map MT unit endpoints. */
  greek_sources?: BriefingGreekSources;
  arrangement: Arrangement;
  sung: SungLine[];
  coverage: {
    units: CoverageUnit[];
    totals: { words: number; once: number; repeated: number; dropped: number };
  };
  liberties: Liberty[];
  summary: { sung_lines: number; open: number; by_kind: Partial<Record<LibertyKind, number>> };
  required_approvals: Record<LibertyKind, number>;
}

export interface Refrain {
  length: number;
  text: string;
  variants: number;
  instances: Array<{ unit_id: string; ref: string; token_ids: string[]; surface: string; text: string }>;
}

export interface ArrangementList {
  psalm_id: string;
  arrangements: Arrangement[];
  refrains: Refrain[];
  required_approvals: Record<LibertyKind, number>;
}

export interface ArrangementDraft {
  psalm_id: string;
  status: CodexRun['status'];
  error: string | null;
  run_id: string;
  view: ArrangementView | null;
}

/* ---- Copyright flags on a setting's lyrics, and rewording with a reason ---- */

export type RewordReason = 'too_close' | 'singability' | 'fidelity' | 'review_request';
export type FlagRisk = 'high' | 'medium' | 'low';

/** The longest word run a line shares with a public-domain translation, found locally. */
export interface LyricOverlap {
  source: string;
  verse: number;
  shared: string;
  words: number;
  ratio: number;
  risk: FlagRisk;
}

export interface LineRevision {
  revision_id: string;
  previous_text: string;
  text: string;
  reason: RewordReason;
  note: string;
  flag_id: string | null;
  proposal_id: string | null;
  /** Codex's wording, when the reviewer edited it before accepting. */
  proposed_text: string | null;
  run_id: string | null;
  finding: string | null;
  overlap: LyricOverlap | null;
  created_by: string;
  created_at: string;
}

export interface LyricFlagLine {
  line_id: string;
  section_label: string;
  text: string;
  overlap: LyricOverlap | null;
}

export interface LyricFlagFinding {
  line_id: string;
  risk: FlagRisk;
  /** The work the line resembles; empty when none. */
  resembles: string;
  basis: 'supplied' | 'recalled' | 'none';
  closeness: 'reproduces' | 'adapts' | 'echoes' | 'none';
  evidence: string;
  direction: string;
}

export interface RewordProposal {
  proposal_id: string;
  line_id: string;
  run_id: string;
  previous_text: string;
  text: string;
  rationale: string;
  status: 'open' | 'accepted' | 'superseded';
  created_by: string;
  created_at: string;
}

export interface LyricFlag {
  flag_id: string;
  service: string;
  message: string;
  status: 'open' | 'accepted' | 'flagged_again';
  previous_flag_id: string | null;
  reported_by: string;
  reported_at: string;
  /** Every written line as it was sent. */
  lines: LyricFlagLine[];
  analysis: {
    run_id: string;
    analysed_at: string;
    analysed_by: string;
    summary: string;
    findings: LyricFlagFinding[];
  } | null;
  proposals: RewordProposal[];
  resolution: {
    outcome: 'accepted' | 'flagged_again';
    note: string;
    next_flag_id: string | null;
    resolved_by: string;
    resolved_at: string;
  } | null;
}

/** Reporting or resolving a flag: the flag now open (or the one resolved), and the setting. */
export interface LyricFlagChange {
  flag_id: string;
  view: ArrangementView;
}

/** One Codex turn on a flag; view is null when nothing was stored. */
export interface LyricFlagRun {
  status: CodexRun['status'];
  error: string | null;
  run_id: string;
  view: ArrangementView | null;
}

/** What importing a pasted translation placed, and where. */
export interface ImportResult {
  psalm_id: string;
  translation_id: string | null;
  layer: string;
  status: CodexRun['status'];
  error: string | null;
  run_id: string;
  title: string;
  /** Guidance the paste carried, added below the translation's own. Empty when none was new. */
  guidance_added: string;
  renderings: Array<{
    unit_id: string;
    ref: string;
    rendering_id: string;
    /** The same text was already there, so nothing was added. */
    unchanged: boolean;
    /** False when reviewed text keeps showing and the import waits as a proposal. */
    shown: boolean;
  }>;
  unplaced: Array<{ text: string; reason: string }>;
  /** Verses the paste does not translate. */
  missing: string[];
}

export type ReadAlongLang = 'he' | 'grc';
export type ReadAlongMode = 'flow' | 'words';

export interface ReadAlongVoice {
  voice_id: string;
  lang: ReadAlongLang;
  label: string;
  note: string;
}

export interface ReadAlongVoices {
  voices: ReadAlongVoice[];
  runtime: { available: boolean; python: string | null; message: string | null };
  divine_name: string;
}

export interface ReadAlongWord {
  token_id: string;
  display: string;
  /** a-z reading used for timing; shown when there is no IPA or transliteration. */
  roman: string;
  ipa: string | null;
  transliteration?: string | null;
  gloss?: string | null;
  lemma?: string | null;
  divine_name?: boolean;
}

export interface ReadAlongVerse {
  unit_id: string;
  lang: ReadAlongLang;
  voice_id: string;
  ref: string;
  dir: 'rtl' | 'ltr';
  cached: boolean;
  words: ReadAlongWord[];
  /** Per mode: the recording and each word's [start, end] in seconds. */
  modes: Record<ReadAlongMode, { audio_url: string; spans: Array<[number, number]> }>;
}
