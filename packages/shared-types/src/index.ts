export type DataMode = "demo" | "live";
export type Freshness = "LIVE" | "DELAYED" | "EOD" | "HISTORICAL" | "STALE" | "UNAVAILABLE";
export type DataQuality = "VALID" | "SUSPECT" | "INVALID" | "UNAVAILABLE";
export type Timeframe = "5m" | "15m" | "30m" | "1h" | "4h" | "1D" | "1W";

export interface NormalizedQuote {
  instrument: string;
  value: string;
  source: string;
  source_timestamp: string;
  received_at: string;
  latency_ms: number;
  freshness: Freshness;
  quality: DataQuality;
  data_mode: DataMode;
}

export interface NormalizedCandle {
  instrument: string;
  timeframe: Timeframe;
  timestamp: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string | null;
  source: string;
  received_at: string;
  latency_ms: number;
  freshness: Freshness;
  quality: DataQuality;
  data_mode: DataMode;
}

export interface InstrumentMetadata {
  provider_symbols: Record<string, string>;
  supported_timeframes: Timeframe[];
  attributes: Record<string, unknown>;
}

export interface Instrument {
  id: string;
  symbol: string;
  display_name: string;
  exchange: string | null;
  asset_class: string;
  market: string;
  currency: string;
  timezone: string;
  tick_size: string;
  analysis_profile: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
  metadata_record: InstrumentMetadata | null;
}

export interface User {
  id: string;
  email: string;
  role: "USER" | "ADMIN";
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: User;
  access_expires_at: string;
  csrf_token: string;
}

export interface DataSourceHealth {
  provider: string;
  capability: string;
  status: string;
  last_update_at: string | null;
  latency_ms: number | null;
  consecutive_failures: number;
  message: string | null;
  details: Record<string, unknown>;
}

export interface SystemHealth {
  status: string;
  data_mode: DataMode;
  websocket_connections: number;
  sources: DataSourceHealth[];
  runtime: RuntimeHealth;
}

export interface ComponentHealth {
  name: string;
  status: "OPERATIONAL" | "DEGRADED" | "UNAVAILABLE";
  required: boolean;
  latency_ms: number | null;
  detail: string | null;
}

export interface RuntimeHealth {
  status: "READY" | "DEGRADED" | "NOT_READY";
  version: string;
  data_mode: DataMode;
  uptime_seconds: number;
  rate_limit_backend: "redis" | "local";
  websocket_connections: number;
  market_stream_running: boolean;
  stream_reconnect_count: number;
  active_provider: string;
  provider_failover_count: number;
  components: ComponentHealth[];
}

export interface MarketEvent<T = Record<string, unknown>> {
  type: string;
  instrument: string;
  sequence: number;
  emitted_at?: string;
  payload: T;
}

export type SwingType = "SWING_HIGH" | "SWING_LOW";
export type StructureClass = "INTERNAL" | "EXTERNAL";
export type SwingLabel = "HH" | "HL" | "LH" | "LL" | "EQH" | "EQL" | "UNCLASSIFIED";
export type ExternalStructure = "BULLISH" | "BEARISH" | "NEUTRAL" | "TRANSITION" | "RANGE" | "INSUFFICIENT_STRUCTURE";
export type InternalStructure = "BULLISH" | "BEARISH" | "NEUTRAL" | "PULLBACK" | "RECOVERY" | "TRANSITION" | "RANGE" | "INSUFFICIENT_STRUCTURE";
export type StructureEventType =
  | "BULLISH_BOS"
  | "BEARISH_BOS"
  | "BULLISH_INTERNAL_CHOCH"
  | "BEARISH_INTERNAL_CHOCH"
  | "BULLISH_EXTERNAL_CHOCH"
  | "BEARISH_EXTERNAL_CHOCH";
export type LiquiditySource = "PDH" | "PDL" | "PDO" | "PDC" | "PWH" | "PWL" | "EQH" | "EQL" | "EXTERNAL_SWING_HIGH" | "EXTERNAL_SWING_LOW" | "SESSION_HIGH" | "SESSION_LOW";
export type LiquidityStatus = "ACTIVE" | "SWEPT" | "RECLAIM_PENDING" | "RECLAIMED" | "FAILED_RECLAIM" | "INVALIDATED";
export type BreakoutState = "NONE" | "BREAKOUT_PENDING" | "BREAKOUT_CONFIRMED" | "BREAKDOWN_PENDING" | "BREAKDOWN_CONFIRMED" | "FAILED_BREAKOUT" | "FAILED_BREAKDOWN" | "RETEST_PENDING" | "RETEST_HOLD" | "RETEST_FAIL";
export type RegimeType = "TRENDING_UP" | "TRENDING_DOWN" | "RANGING" | "COMPRESSION" | "EXPANSION" | "HIGH_VOLATILITY" | "LOW_VOLATILITY" | "TRANSITION";

export interface SwingPoint {
  id: string;
  instrument: string;
  timeframe: Timeframe;
  price: string;
  swing_type: SwingType;
  pivot_timestamp: string;
  confirmed_at: string;
  detected_at: string;
  structure_class: StructureClass;
  label: SwingLabel;
  strength: number;
  atr: string;
  engine_version: string;
}

export interface StructureEvent {
  id: string;
  instrument: string;
  timeframe: Timeframe;
  event_type: StructureEventType;
  structure_class: StructureClass;
  broken_swing_id: string;
  broken_level: string;
  break_close: string;
  penetration_atr: string;
  relative_volume: string | null;
  acceptance: string;
  quality: number;
  occurred_at: string;
  confirmed_at: string;
  engine_version: string;
  metadata: Record<string, unknown>;
}

export interface LiquidityLevel {
  id: string;
  instrument: string;
  timeframe: Timeframe;
  source_type: LiquiditySource;
  lower_bound: string;
  upper_bound: string;
  reference_price: string;
  strength: number;
  touch_count: number;
  first_seen_at: string;
  last_seen_at: string;
  confirmed_at: string;
  status: LiquidityStatus;
  engine_version: string;
  metadata: Record<string, unknown>;
}

export interface LiquidityEvent {
  id: string;
  instrument: string;
  timeframe: Timeframe;
  event_type: string;
  level_id: string;
  level_type: LiquiditySource;
  level: string;
  extreme: string;
  status: LiquidityStatus;
  reclaimed: boolean;
  strength: number;
  occurred_at: string;
  confirmed_at: string;
  engine_version: string;
  metadata: Record<string, unknown>;
}

export interface BreakoutEvent {
  id: string;
  instrument: string;
  timeframe: Timeframe;
  state: BreakoutState;
  level_id: string;
  level: string;
  close: string;
  penetration_atr: string;
  acceptance: string;
  quality: number;
  available_components: string[];
  missing_components: string[];
  occurred_at: string;
  confirmed_at: string;
  engine_version: string;
  metadata: Record<string, unknown>;
}

export interface MarketStructureSnapshot {
  instrument: string;
  timeframe: Timeframe;
  as_of: string;
  engine_version: string;
  profile: string;
  external_structure: ExternalStructure;
  internal_structure: InternalStructure;
  regime: RegimeType;
  swings: SwingPoint[];
  structure_events: StructureEvent[];
  liquidity_levels: LiquidityLevel[];
  liquidity_events: LiquidityEvent[];
  breakout_events: BreakoutEvent[];
  last_bos: StructureEvent | null;
  last_choch: StructureEvent | null;
  breakout_state: BreakoutState;
  freshness: Freshness;
  data_quality: DataQuality;
  available: boolean;
  unavailable_reason: string | null;
}

export interface MultiTimeframeState {
  instrument: string;
  as_of: string;
  engine_version: string;
  structure: Partial<Record<Timeframe, string>>;
  higher_timeframe: string;
  intraday: string;
  lower_timeframe: string;
  alignment: string;
  summary: string;
  freshness: Freshness;
  data_quality: DataQuality;
}

export interface RegimeState {
  id: string;
  instrument: string;
  timeframe: Timeframe;
  regime: RegimeType;
  atr_percentile: string | null;
  directional_efficiency: string | null;
  range_atr: string | null;
  as_of: string;
  engine_version: string;
}

export type Availability = "AVAILABLE" | "PARTIAL" | "UNAVAILABLE";
export type GoldSessionName = "ASIA" | "LONDON" | "NEW_YORK";
export type GoldSessionStatus = "UPCOMING" | "OPEN" | "CLOSED" | "UNAVAILABLE";
export type EventImportance = "LOW" | "MEDIUM" | "HIGH";
export type EconomicEventStatus = "UPCOMING" | "LIVE" | "RELEASED" | "CANCELLED";
export type EventModeStatus = "ACTIVE" | "INACTIVE" | "UNAVAILABLE";
export type EvidenceQuality = "HIGH" | "MEDIUM" | "LOW" | "INSUFFICIENT";
export type AnalysisAction =
  | "BUY_CANDIDATE"
  | "SELL_CANDIDATE"
  | "WAIT"
  | "SETUP_FORMING"
  | "NO_SETUP";

export interface CapabilityState {
  capability: string;
  scope: string;
  availability: Availability;
  source: string | null;
  freshness: Freshness;
  quality: DataQuality;
  as_of: string;
  reason: string | null;
}

export interface GoldSessionState {
  session: GoldSessionName;
  venue_timezone: string;
  venue_date: string;
  starts_at: string;
  ends_at: string;
  status: GoldSessionStatus;
  open: string | null;
  high: string | null;
  low: string | null;
  close: string | null;
  range: string | null;
  candle_count: number;
  sweep_events: string[];
  breakout_events: string[];
  freshness: Freshness;
  quality: DataQuality;
}

export interface GoldSessionsSnapshot {
  instrument: "XAUUSD";
  as_of: string;
  engine_version: string;
  sessions: GoldSessionState[];
  freshness: Freshness;
  quality: DataQuality;
}

export interface MacroObservation {
  code: string;
  label: string;
  available: boolean;
  value: string | null;
  change: string | null;
  unit: string | null;
  frequency: string | null;
  source: string | null;
  observed_at: string | null;
  received_at: string | null;
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface GoldMacroState {
  as_of: string;
  availability: Availability;
  state: string;
  components: MacroObservation[];
  limitations: string[];
}

export interface EconomicEvent {
  id: string;
  name: string;
  category: string;
  scheduled_at: string;
  importance: EventImportance;
  previous: string | null;
  consensus: string | null;
  actual: string | null;
  affected_assets: string[];
  status: EconomicEventStatus;
  source: string;
  freshness: Freshness;
  quality: DataQuality;
  metadata: Record<string, unknown>;
}

export interface EconomicEventCalendar {
  as_of: string;
  availability: Availability;
  events: EconomicEvent[];
  source: string | null;
  reason: string | null;
}

export interface EventModeState {
  status: EventModeStatus;
  as_of: string;
  next_event: EconomicEvent | null;
  minutes_until: number | null;
  market_condition: string | null;
  breakout_reliability: string;
  reason: string;
}

export interface GoldMarketState {
  instrument: "XAUUSD";
  as_of: string;
  engine_version: string;
  available: boolean;
  quote: NormalizedQuote | null;
  price_change: string | null;
  price_change_percent: string | null;
  structure: MultiTimeframeState | null;
  spot_state: MarketStructureSnapshot | null;
  structural_liquidity: {
    scope: "STRUCTURAL_LIQUIDITY";
    nearest_above: LiquidityLevel | null;
    nearest_below: LiquidityLevel | null;
    recent_sweep: LiquidityEvent | null;
  };
  comex_exchange_liquidity: CapabilityState;
  breakout: {
    state: string;
    quality: number | null;
    event: BreakoutEvent | null;
  };
  sessions: GoldSessionsSnapshot;
  macro: GoldMacroState;
  economic_events: EconomicEventCalendar;
  event_mode: EventModeState;
  freshness: Freshness;
  data_quality: DataQuality;
  limitations: string[];
}

export interface AnalysisSection {
  bias: string;
  explanation: string;
  facts: string[];
  unknowns: string[];
}

export interface GoldAnalysis {
  instrument: "XAUUSD";
  as_of: string;
  engine_version: string;
  generation_mode: "DETERMINISTIC" | "AI_PROVIDER";
  ai_status: "AVAILABLE" | "UNAVAILABLE";
  market_state: string;
  summary: string;
  evidence_quality: EvidenceQuality;
  structure: AnalysisSection;
  liquidity: AnalysisSection;
  macro: AnalysisSection;
  event_risk: string;
  action: AnalysisAction;
  bull_case: string;
  bear_case: string;
  range_case: string;
  confirmation: string[];
  invalidation: string[];
  counter_evidence: string[];
  risks: string[];
  data_limitations: string[];
}

export type BreadthLabel =
  | "STRONG"
  | "POSITIVE"
  | "MIXED"
  | "WEAK"
  | "VERY_WEAK"
  | "INSUFFICIENT_COVERAGE";
export type RelativeStrengthLabel = "STRONG" | "NEUTRAL" | "WEAK" | "UNAVAILABLE";
export type CorporateMateriality = "LOW" | "MEDIUM" | "HIGH" | "UNKNOWN";

export interface IndiaCapabilityState {
  capability: string;
  availability: Availability;
  as_of: string;
  source: string | null;
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface IndiaIndexState {
  symbol: string;
  display_name: string;
  as_of: string;
  available: boolean;
  price: string | null;
  change: string | null;
  change_percent: string | null;
  structure: MultiTimeframeState | null;
  regime: RegimeType | null;
  source: string | null;
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface StockUniverseMember {
  symbol: string;
  company: string;
  sector: string;
  benchmark_symbol: string;
  sector_benchmark_symbol: string | null;
  breadth_eligible: boolean;
  available: boolean;
  price: string | null;
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface StockUniverseState {
  as_of: string;
  availability: Availability;
  expected_count: number;
  available_count: number;
  members: StockUniverseMember[];
  reason: string | null;
}

export interface IndiaBreadthState {
  as_of: string;
  engine_version: string;
  availability: Availability;
  label: BreadthLabel;
  universe_size: number;
  valid_constituents: number;
  coverage_percent: string;
  advancers: number | null;
  decliners: number | null;
  unchanged: number | null;
  advance_decline_ratio: string | null;
  new_highs: number | null;
  new_lows: number | null;
  percent_above_20dma: string | null;
  percent_above_50dma: string | null;
  percent_above_200dma: string | null;
  up_volume: string | null;
  down_volume: string | null;
  volume_scope: string;
  missing_metrics: string[];
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface SectorStrength {
  sector: string;
  index_symbol: string;
  score: number;
  rank: number;
  return_1d: string | null;
  return_5d: string | null;
  return_20d: string | null;
  relative_return_5d: string | null;
  breadth_percent: string | null;
  volume_ratio: string | null;
  component_scores: Record<string, number>;
  missing_components: string[];
  freshness: Freshness;
  quality: DataQuality;
}

export interface SectorRotationState {
  as_of: string;
  engine_version: string;
  availability: Availability;
  expected_sectors: number;
  ranked_sectors: number;
  rankings: SectorStrength[];
  strongest: string | null;
  weakest: string | null;
  reason: string | null;
}

export interface RelativeStrengthSnapshot {
  symbol: string;
  company: string;
  sector: string;
  as_of: string;
  engine_version: string;
  availability: Availability;
  score: number | null;
  versus_market: RelativeStrengthLabel;
  versus_sector: RelativeStrengthLabel;
  stock_return_1d: string | null;
  stock_return_5d: string | null;
  stock_return_20d: string | null;
  market_relative_5d: string | null;
  sector_relative_5d: string | null;
  benchmark_symbol: string;
  sector_benchmark_symbol: string | null;
  missing_components: string[];
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface CorporateAnnouncement {
  id: string;
  symbol: string;
  company: string;
  title: string;
  category: string;
  published_at: string;
  source: string;
  source_reference: string;
  attachment_reference: string | null;
  materiality: CorporateMateriality;
  affected_segments: string[];
  estimated_financial_impact: string | null;
  freshness: Freshness;
  quality: DataQuality;
  metadata: Record<string, unknown>;
}

export interface CorporateEventState {
  as_of: string;
  availability: Availability;
  events: CorporateAnnouncement[];
  source: string | null;
  reason: string | null;
}

export interface IndiaIndicesState {
  as_of: string;
  nifty: IndiaIndexState;
  banknifty: IndiaIndexState;
}

export interface IndiaMarketState {
  market: "INDIA";
  as_of: string;
  engine_version: string;
  available: boolean;
  indices: IndiaIndicesState;
  universe: StockUniverseState;
  breadth: IndiaBreadthState;
  sector_rotation: SectorRotationState;
  relative_strength: RelativeStrengthSnapshot[];
  corporate_events: CorporateEventState;
  fii_dii: IndiaCapabilityState;
  freshness: Freshness;
  quality: DataQuality;
  limitations: string[];
}

export type NewsSourceTier = "OFFICIAL" | "LICENSED" | "SUPPLEMENTAL";
export type NewsCategory =
  | "MACRO"
  | "MONETARY_POLICY"
  | "INFLATION"
  | "LABOR"
  | "GEOPOLITICS"
  | "EARNINGS"
  | "GUIDANCE"
  | "ORDER_WIN"
  | "CONTRACT_LOSS"
  | "M&A"
  | "CAPEX"
  | "MANAGEMENT_CHANGE"
  | "DIVIDEND"
  | "BUYBACK"
  | "STOCK_SPLIT"
  | "FUND_RAISE"
  | "DEBT"
  | "CREDIT_RATING"
  | "REGULATORY_ACTION"
  | "LEGAL"
  | "PRODUCT"
  | "SECTOR"
  | "OTHER";
export type NewsSentiment = "POSITIVE" | "NEGATIVE" | "MIXED" | "NEUTRAL";
export type NewsMateriality = "HIGH" | "MEDIUM" | "LOW" | "UNKNOWN";
export type NewsEntityType = "INSTRUMENT" | "COMPANY" | "SECTOR" | "INSTITUTION" | "TOPIC";
export type NewsMappingMethod = "EXPLICIT_SYMBOL" | "COMPANY_NAME" | "EXACT_KEYWORD";
export type NewsAlertSeverity = "HIGH" | "MEDIUM" | "LOW";
export type NewsAlertStatus = "ACTIVE" | "ACKNOWLEDGED" | "DISMISSED";

export interface ExtractedNewsEntity {
  entity_type: NewsEntityType;
  value: string;
  normalized_value: string;
  extraction_method: NewsMappingMethod;
  confidence: number;
}

export interface NewsMarketReaction {
  symbol: string;
  availability: Availability;
  as_of: string;
  window_minutes: number;
  baseline_at: string | null;
  observed_at: string | null;
  price_change_percent: string | null;
  volume_ratio: string | null;
  confirmed: boolean;
  reason: string | null;
}

export interface NewsArticle {
  id: string;
  provider_article_id: string;
  source: string;
  source_tier: NewsSourceTier;
  source_reference: string;
  title: string;
  summary: string | null;
  published_at: string;
  received_at: string;
  language: string;
  category: NewsCategory;
  sentiment: NewsSentiment;
  materiality: NewsMateriality;
  evidence_quality: EvidenceQuality;
  original_importance: number;
  current_importance: number;
  entities: ExtractedNewsEntity[];
  affected_assets: string[];
  affected_sectors: string[];
  reactions: NewsMarketReaction[];
  market_reaction_confirmed: boolean;
  engine_version: string;
  freshness: Freshness;
  quality: DataQuality;
  expires_at: string;
}

export interface NewsProviderCapability {
  capability: "NEWS_INGESTION";
  availability: Availability;
  as_of: string;
  provider: string | null;
  source_tier: NewsSourceTier | null;
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface NewsFeed {
  as_of: string;
  availability: Availability;
  total: number;
  articles: NewsArticle[];
  capability: NewsProviderCapability;
  active_filters: Record<string, string | string[]>;
  reason: string | null;
}

export interface NewsImpactAlert {
  id: string;
  article_id: string;
  alert_type: string;
  severity: NewsAlertSeverity;
  instrument: string | null;
  title: string;
  message: string;
  triggered_at: string;
  status: NewsAlertStatus;
  payload: Record<string, unknown>;
}

export interface NewsAlertFeed {
  as_of: string;
  alerts: NewsImpactAlert[];
}

export type AlertSourceType = "NEWS" | "SETUP";
export type AlertStatus = "ACTIVE" | "ACKNOWLEDGED" | "DISMISSED";
export type AlertSeverity = "HIGH" | "MEDIUM" | "LOW";

export interface AlertEvent {
  id: string;
  source_type: AlertSourceType;
  reference_id: string | null;
  instrument: string | null;
  alert_type: string;
  severity: AlertSeverity;
  title: string;
  message: string;
  triggered_at: string;
  status: AlertStatus;
  freshness: Freshness;
  quality: DataQuality;
  payload: Record<string, unknown>;
}

export interface AlertEventFeed {
  as_of: string;
  total: number;
  active_filters: Record<string, string | string[]>;
  alerts: AlertEvent[];
  limit: number;
  offset: number;
  reason: string | null;
}

export interface AlertEventSummary {
  as_of: string;
  total: number;
  active: number;
  acknowledged: number;
  dismissed: number;
  by_source_type: Record<string, number>;
  by_severity: Record<string, number>;
  most_recent_at: string | null;
}

export type SetupMarket = "GOLD" | "INDIA";
export type SetupDirection = "BULLISH" | "BEARISH" | "NEUTRAL";
export type SetupStatus = "READY" | "FORMING" | "WAIT" | "INVALIDATED" | "EXPIRED";
export type SetupType =
  | "BREAKOUT_CONTINUATION"
  | "BREAKDOWN_CONTINUATION"
  | "LIQUIDITY_RECLAIM"
  | "TREND_PULLBACK"
  | "RELATIVE_STRENGTH_WATCH"
  | "STRUCTURE_WATCH";
export type SetupAction =
  | "BUY_CANDIDATE"
  | "SELL_CANDIDATE"
  | "WAIT"
  | "SETUP_FORMING"
  | "NO_SETUP";
export type SetupComponentKey =
  | "structure"
  | "volume"
  | "liquidity"
  | "relative_strength"
  | "sector"
  | "market_breadth"
  | "news"
  | "location_risk"
  | "flow"
  | "macro"
  | "breakout_quality"
  | "session_context"
  | "news_events"
  | "location";

export interface SetupReferenceLevel {
  label: string;
  value: string;
  timeframe: Timeframe;
  role: string;
  source_id: string;
}

export interface SetupComponentScore {
  key: SetupComponentKey;
  label: string;
  weight: number;
  availability: Availability;
  raw_score: number | null;
  weighted_points: string;
  evidence: string[];
  rationale_codes: string[];
  limitations: string[];
}

export interface SetupScoringProfile {
  name: string;
  market: SetupMarket;
  weights: Partial<Record<SetupComponentKey, number>>;
  ready_threshold: number;
  forming_threshold: number;
  minimum_completeness: number;
  horizon_minutes: number;
}

export interface SetupCandidate {
  id: string;
  symbol: string;
  display_name: string;
  market: SetupMarket;
  as_of: string;
  detected_at: string;
  expires_at: string;
  engine_version: string;
  scoring_profile: string;
  setup_type: SetupType;
  direction: SetupDirection;
  status: SetupStatus;
  action_label: SetupAction | null;
  setup_quality: number;
  evidence_completeness: number;
  rank: number | null;
  price: string;
  components: SetupComponentScore[];
  why: string[];
  confirmation: string[];
  invalidation: string[];
  reference_levels: SetupReferenceLevel[];
  risks: string[];
  counter_thesis: string;
  counter_evidence: string[];
  limitations: string[];
  terminal_reason: string | null;
  freshness: Freshness;
  quality: DataQuality;
  input_versions: Record<string, string>;
}

export interface SetupScanFeed {
  as_of: string;
  availability: Availability;
  engine_version: string;
  scope: string;
  total: number;
  scanned_instruments: number;
  candidates: SetupCandidate[];
  active_filters: Record<string, string | string[]>;
  profiles: SetupScoringProfile[];
  reason: string | null;
}

export interface SetupScanSummary {
  as_of: string;
  availability: Availability;
  engine_version: string;
  scanned_instruments: number;
  ready: number;
  forming: number;
  wait: number;
  invalidated: number;
  expired: number;
  gold_candidates: number;
  india_candidates: number;
  average_completeness: number;
  reason: string | null;
}

export interface SetupHistory {
  symbol: string;
  as_of: string;
  snapshots: SetupCandidate[];
}

export type AttributionWindow = "15m" | "1h" | "TODAY" | "WEEK";
export type MoveDirection = "UP" | "DOWN" | "FLAT";
export type EvidenceDirection = "SUPPORTS_MOVE" | "CONFLICTS_MOVE" | "NEUTRAL";
export type EvidenceType =
  | "NEWS"
  | "CORPORATE_EVENT"
  | "MACRO"
  | "FUTURES_FLOW"
  | "INSTITUTIONAL_FLOW"
  | "MARKET_BREADTH"
  | "SECTOR_ROTATION"
  | "RELATIVE_STRENGTH"
  | "VOLUME"
  | "STRUCTURE"
  | "LIQUIDITY"
  | "BREAKOUT"
  | "REGIME";
export type EvidenceCategory =
  | "PRIMARY_DRIVER"
  | "SUPPORTING_DRIVER"
  | "TECHNICAL_AMPLIFIER"
  | "FLOW"
  | "CONFLICTING_EVIDENCE";
export type ClaimLanguage =
  | "Most consistent with"
  | "Likely contributor"
  | "Supporting factor"
  | "Technical amplifier"
  | "Conflicting evidence"
  | "Uncertain";

export interface AttributionCapability {
  capability: string;
  availability: Availability;
  weight: number;
  source: string | null;
  freshness: Freshness;
  quality: DataQuality;
  reason: string | null;
}

export interface AttributionPriceMove {
  start_at: string;
  end_at: string;
  start_price: string;
  end_price: string;
  absolute_change: string;
  percent_change: string;
  direction: MoveDirection;
  high: string;
  low: string;
  candle_count: number;
  volume_ratio: string | null;
  timeframe: Timeframe;
  source: string;
  freshness: Freshness;
  quality: DataQuality;
}

export interface RankedAttributionEvidence {
  id: string;
  rank: number;
  category: EvidenceCategory;
  claim_language: ClaimLanguage;
  evidence_type: EvidenceType;
  title: string;
  detail: string;
  direction: EvidenceDirection;
  score: number;
  observed_at: string;
  source: string;
  source_reference: string | null;
  quality: DataQuality;
  values: Record<string, string | number | boolean | null>;
  rationale_codes: string[];
  limitations: string[];
}

export interface AttributionTimelineEvent {
  id: string;
  occurred_at: string;
  event_type: EvidenceType;
  title: string;
  detail: string;
  source: string;
  evidence_id: string | null;
  importance: number;
  quality: DataQuality;
}

export interface WhyMovedAttribution {
  symbol: string;
  display_name: string;
  as_of: string;
  window: AttributionWindow;
  window_start: string;
  engine_version: string;
  availability: Availability;
  price_move: AttributionPriceMove;
  primary_driver: RankedAttributionEvidence | null;
  supporting_drivers: RankedAttributionEvidence[];
  technical_amplifiers: RankedAttributionEvidence[];
  flow_evidence: RankedAttributionEvidence[];
  conflicting_evidence: RankedAttributionEvidence[];
  timeline: AttributionTimelineEvent[];
  evidence_quality: EvidenceQuality;
  attribution_confidence: number;
  evidence_completeness: number;
  summary: string;
  disclaimer: string;
  capabilities: AttributionCapability[];
  limitations: string[];
  input_versions: Record<string, string>;
}

export interface WhyMovedInstrument {
  symbol: string;
  display_name: string;
  market: string;
  asset_class: string;
  timezone: string;
}

export interface WhyMovedInstrumentCatalog {
  as_of: string;
  engine_version: string;
  instruments: WhyMovedInstrument[];
}

export type AIIntent =
  | "MARKET_SUMMARY"
  | "WHY_MOVED"
  | "STRUCTURE"
  | "LIQUIDITY"
  | "BREAKOUT"
  | "MARKET_BREADTH"
  | "SECTOR_STRENGTH"
  | "SETUP_DISCOVERY"
  | "SETUP_EXPLANATION"
  | "DATA_HEALTH";
export type AIClaimType = "FACT" | "INFERENCE" | "SCENARIO" | "UNKNOWN";
export type AIGenerationMode = "DETERMINISTIC" | "AI_PROVIDER";
export type AIProviderStatus = "AVAILABLE" | "UNAVAILABLE" | "ERROR";
export type AISectionKey =
  | "CURRENT_STATE"
  | "WHAT_HAPPENED"
  | "WHY"
  | "STRUCTURE"
  | "LIQUIDITY"
  | "MACRO_MARKET_CONTEXT"
  | "NEWS"
  | "BULL_CASE"
  | "BEAR_CASE"
  | "RANGE_CASE"
  | "INVALIDATION"
  | "WHAT_TO_WATCH_NEXT"
  | "DATA_QUALITY";

export interface AICitation {
  id: string;
  tool_name: string;
  label: string;
  source: string;
  source_reference: string;
  as_of: string;
  freshness: Freshness;
  quality: DataQuality;
}

export interface AIAnswerSection {
  key: AISectionKey;
  title: string;
  claim_type: AIClaimType;
  summary: string;
  bullets: string[];
  citation_ids: string[];
}

export interface AIToolCall {
  name: string;
  arguments: Record<string, string | number | boolean | null>;
  succeeded: boolean;
  observed_at: string;
  error: string | null;
}

export interface AIChatResponse {
  analysis_id: string;
  question: string;
  intent: AIIntent;
  scope: string;
  instrument: string | null;
  as_of: string;
  engine_version: string;
  generation_mode: AIGenerationMode;
  provider_status: AIProviderStatus;
  provider: string | null;
  model: string | null;
  market_state: string;
  action: string;
  evidence_quality: EvidenceQuality;
  summary: string;
  sections: AIAnswerSection[];
  bull_case: string | null;
  bear_case: string | null;
  range_case: string | null;
  confirmation: string[];
  invalidation: string[];
  risks: string[];
  what_to_watch: string[];
  data_limitations: string[];
  citations: AICitation[];
  tool_calls: AIToolCall[];
  disclaimer: string;
}

export interface AICapabilities {
  as_of: string;
  engine_version: string;
  provider_status: AIProviderStatus;
  provider: string | null;
  model: string | null;
  generation_mode: AIGenerationMode;
  tools: string[];
  suggested_questions: string[];
  limitations: string[];
}

export interface AIHistoryItem {
  analysis_id: string;
  requested_at: string;
  completed_at: string | null;
  question: string;
  intent: AIIntent;
  instrument: string | null;
  status: string;
  generation_mode: AIGenerationMode;
  provider_status: AIProviderStatus;
  summary: string | null;
}

export interface AIHistory {
  as_of: string;
  items: AIHistoryItem[];
}
