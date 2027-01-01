/**
 * Short names for the API v1 answer shapes, taken from the generated OpenAPI types.
 *
 * Every type here is an alias of `components['schemas'][...]` in
 * `schema.d.ts`, which `npm run gen:api` generates from
 * `docs/api/openapi.json` and CI checks for drift (ADR-035 decision 5). A
 * missing value is `null` in these shapes, never `0` (invariant 1).
 *
 * @example
 * ```ts
 * import type { DeviceRow } from '#lib/api/types.ts';
 * const name = (row: DeviceRow) => row.name;
 * ```
 *
 * @packageDocumentation
 */
import type { components } from './schema.d.ts';

type Schemas = components['schemas'];

export type AnnotationOut = Schemas['AnnotationOut'];
export type AnnotationPatch = Schemas['AnnotationPatch'];
export type BucketCounts = Schemas['BucketCounts'];
export type BulkOut = Schemas['BulkOut'];
export type CollectorMode = Schemas['CollectorMode'];
export type CollectorRecord = Schemas['CollectorRecord'];
export type CriteriaView = Schemas['CriteriaView'];
export type DashboardCreate = Schemas['DashboardCreate'];
export type DashboardOut = Schemas['DashboardOut'];
export type DashboardPage = Schemas['DashboardPage'];
export type DashboardPatch = Schemas['DashboardPatch'];
export type DashboardSummary = Schemas['DashboardSummary'];
export type DashboardView = Schemas['DashboardView'];
export type DeviceWidgetView = Schemas['DeviceWidgetView'];
export type PinnedEntry = Schemas['PinnedEntry'];
export type PinnedWidgetView = Schemas['PinnedWidgetView'];
export type RankingWidgetView = Schemas['RankingWidgetView'];
export type SelectionWidgetView = Schemas['SelectionWidgetView'];
export type WidgetIn = NonNullable<DashboardCreate['widgets']>[number];
export type InterfaceCriteriaIn = Schemas['InterfaceCriteriaIn'];
export type DeviceCriteriaIn = Schemas['DeviceCriteriaIn'];
export type DeviceBatchIn = Schemas['DeviceBatchIn'];
export type DeviceBatchOut = Schemas['DeviceBatchOut'];
export type DeviceCreate = Schemas['DeviceCreate'];
export type DeviceMove = Schemas['DeviceMove'];
export type DevicePatch = Schemas['DevicePatch'];
export type DeviceRecordOut = Schemas['DeviceRecordOut'];
export type CredentialOut = Schemas['CredentialOut'];
export type WidgetView = Schemas['WidgetView'];
export type CheckAnswer = Schemas['CheckAnswerOut'];
export type CollectorHealth = Schemas['CollectorHealthView'];
export type CollectorOut = Schemas['CollectorOut'];
export type CollectorPage = Schemas['CollectorPage'];
export type Coverage = Schemas['CoverageView'];
export type DeviceDetail = Schemas['DeviceDetailView'];
/** A device's answer as the client reads it: each fact's label and reading come as a list. */
export type DeviceAnswer = Omit<DeviceDetail, 'facts'> & { facts: readonly (readonly unknown[])[] };
export type DeviceListPage = Schemas['DeviceListPage'];
export type DeviceRow = Schemas['DeviceRow'];
export type HardwareView = Schemas['HardwareView'];
export type HardwareHistory = Schemas['HardwareHistory'];
export type MissingReason = Schemas['MissingReason'];
export type DeviceSort = Schemas['DeviceSort'];
export type DeviceSummary = Schemas['DeviceSummary'];
export type ErrorEnvelope = Schemas['ErrorEnvelope'];
export type ErrorRow = Schemas['ErrorRow'];
export type EventFeed = Schemas['EventFeed'];
export type ExcludedRow = Schemas['ExcludedRow'];
export type GraphBatchView = Schemas['GraphBatchView'];
export type GraphKind = Schemas['GraphKind'];
export type GraphView = Schemas['GraphView'];
export type HealthInfo = Schemas['HealthInfo'];
export type HealthView = Schemas['HealthView'];
export type IdentityEntry = Schemas['IdentityEntryOut'];
export type IdentityHistoryPage = Schemas['IdentityHistoryPage'];
export type InterfaceDetail = Schemas['InterfaceDetail'];
export type InterfaceListPage = Schemas['InterfaceListPage'];
export type InterfaceListRow = Schemas['InterfaceListRow'];
export type InterfaceListView = Schemas['InterfaceListView'];
export type InterfaceOut = Schemas['InterfaceOut'];
export type InterfaceRef = Schemas['InterfaceRef'];
export type InterfaceRow = Schemas['InterfaceRow'];
export type InterfaceSort = Schemas['InterfaceSort'];
export type InventorySourceOut = Schemas['InventorySourceOut'];
export type KioskIssued = Schemas['KioskIssued'];
export type KioskTokenOut = Schemas['KioskTokenOut'];
export type KioskTokenPage = Schemas['KioskTokenPage'];
export type LabelPage = Schemas['LabelPage'];
export type LatencyView = Schemas['LatencyView'];
export type LinkView = Schemas['LinkView'];
export type Marker = Schemas['MarkerView'];
export type MarkerKind = Schemas['MarkerKind'];
export type OperationKind = Schemas['OperationKind'];
export type OperationOut = Schemas['OperationOut'];
export type OperationBatch = Schemas['OperationBatch'];
export type OperationPage = Schemas['OperationPage'];
export type OperationResult = Schemas['OperationResult'];
export type OverviewView = Schemas['OverviewView'];
export type PageInfo = Schemas['PageInfo'];
export type Point = Schemas['PointView'];
export type PositionLatency = Schemas['PositionLatency'];
export type RangePreset = Schemas['RangePreset'];
export type RankingWindow = Schemas['RankingWindow'];
export type ErrorRanking = Schemas['RankingView_ErrorRow_'];
export type UtilizationRanking = Schemas['RankingView_UtilizationRow_'];
export type Reading = Schemas['Reading'];
export type Reference = Schemas['ReferenceView'];
export type RegionCreate = Schemas['RegionCreate'];
export type RegionOut = Schemas['RegionOut'];
export type RegionPatch = Schemas['RegionPatch'];
export type RegionRecordOut = Schemas['RegionRecordOut'];
export type Resolution = Schemas['ResolutionView'];
export type ReviewOut = Schemas['ReviewOut'];
export type ReviewPage = Schemas['ReviewPage'];
export type DelayRow = Schemas['DelayRow'];
export type KindCount = Schemas['KindCount'];
export type SiteBoardView = Schemas['SiteBoardView'];
export type SiteOrderChange = Schemas['SiteOrderChange'];
export type SiteOrderOut = Schemas['SiteOrderOut'];
export type SiteSummary = Schemas['SiteSummary'];
export type StateCount = Schemas['StateCount'];
export type TroubleRow = Schemas['TroubleRow'];
export type SearchHit = Schemas['SearchHit'];
export type SearchKind = Schemas['SearchKind'];
export type SearchView = Schemas['SearchView'];
export type Series = Schemas['SeriesView'];
export type SessionInfo = Schemas['SessionInfo'];
export type SiteCreate = Schemas['SiteCreate'];
export type SiteOut = Schemas['SiteOut'];
export type SitePage = Schemas['SitePage'];
export type SitePatch = Schemas['SitePatch'];
export type SiteRecordOut = Schemas['SiteRecordOut'];
export type SmokePoint = Schemas['SmokePoint'];
export type SourceChoice = Schemas['SourceChoice'];
export type StateSegment = Schemas['StateSegment'];
export type StatusBucket = Schemas['StatusBucket'];
export type StatusColor = Schemas['StatusColor'];
export type StatusView = Schemas['StatusView'];
export type TagChange = Schemas['TagChange'];
export type TagChangeOut = Schemas['TagChangeOut'];
export type TimelineView = Schemas['TimelineView'];
export type Unit = Schemas['UnitView'];
export type UtilizationRow = Schemas['UtilizationRow'];
export type VersionInfo = Schemas['VersionInfo'];
export type WindowView = Schemas['WindowView'];
export type KeywordIn = Schemas['KeywordIn'];
export type KeywordList = Schemas['KeywordList'];
export type KeywordOut = Schemas['KeywordOut'];
export type KeywordPatch = Schemas['KeywordPatch'];
export type KeywordSaved = Schemas['KeywordSaved'];
export type KeywordTried = Schemas['KeywordTried'];
export type LinkWord = Schemas['LinkWord'];
export type DelayCollector = Schemas['DelayCollector'];
export type DelayCounts = Schemas['DelayCounts'];
export type DelayPage = Schemas['DelayPage'];
export type DelayPosition = Schemas['DelayPosition'];
export type DeviceChoice = Schemas['DeviceChoice'];
export type DeviceRef = Schemas['DeviceRef'];
export type DisplayOut = Schemas['DisplayOut'];
export type Moves = Schemas['Moves'];
export type LatencyAnswer = Schemas['DelayPage'];
export type SpreadView = Schemas['SpreadView'];
export type SectionView = Schemas['SectionView'];
export type SelectionView = Schemas['SelectionView'];
export type Shadows = Schemas['Shadows'];
export type SiteGraphView = Schemas['SiteGraphView'];
export type VolumeBatchView = Schemas['VolumeBatchView'];
export type VolumeView = Schemas['VolumeView'];
/** A term of a selection of devices, as a section holds it (E.61 #7). */
export type SectionTerm = NonNullable<Schemas['DevicesIn']['devices']>[number];
