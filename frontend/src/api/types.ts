import type { components } from "./generated";

/** Short aliases for the generated API schemas (T3). Never hand-write a shape that exists here. */
export type S = components["schemas"];
export type Incident = S["Incident"];
export type Alert = S["Alert"];
export type Diagnosis = S["Diagnosis"];
export type SafetyResult = S["SafetyResult"];
export type ActionSimulation = S["ActionSimulation"];
export type Prediction = S["Prediction"];
export type GraphContext = S["GraphContext"];
export type Forecast = S["Forecast"];
export type SourceStatus = S["SourceStatus"];
export type TelemetryMetrics = S["TelemetryMetrics"];
export type Mechanism = S["Mechanism"];
export type MetricQuality = S["MetricQuality"];
export type DataSource = S["DataSource"];
export type TelemetryFrame = S["TelemetryFrame"];
export type StateResponse = S["StateResponse"];
export type GroundTruth = S["GroundTruth"];
export type InjectRequest = S["InjectRequest"];
export type FaultType = S["FaultType"];
export type Topology = S["Topology"];
export type HelloMessage = S["HelloMessage"];
export type FramesMessage = S["FramesMessage"];
export type EventMessage = S["EventMessage"];
export type PredictionsMessage = S["PredictionsMessage"];
export type AlertMessage = S["AlertMessage"];
export type IncidentMessage = S["IncidentMessage"];
export type EngineInfo = S["EngineInfo"];
export type NodeDetail = S["NodeDetail"];
export type Neighbourhood = S["Neighbourhood"];
export type Localisation = S["Localisation"];
export type RankedCandidate = S["RankedCandidate"];
export type GraphNeighbour = S["GraphNeighbour"];
export type IncidentStatus = S["IncidentStatus"];
export type AuditDecision = S["AuditDecision"];
export type AuditEvent = S["AuditEvent"];
export type AuditExport = S["AuditExport"];
export type MetricChange = S["MetricChange"];
export type ModelInfo = S["ModelInfo"];
export type CalibrationInfo = S["CalibrationInfo"];
export type MetricGraphResponse = S["MetricGraphResponse"];
export type CausalGraphResponse = S["CausalGraphResponse"];
export type CausalEdge = S["CausalEdge"];
export type RetrievedContext = S["RetrievedContext"];
export type EvidenceItem = S["EvidenceItem"];
export type Explanation = S["Explanation"];
export type MetricChangeExplained = S["MetricChangeExplained"];
export type Provenance = S["Provenance"];
export type ProvenanceStep = S["ProvenanceStep"];
export type Observatory = S["Observatory"];
export type MetricDistribution = S["MetricDistribution"];
export type UploadResult = S["UploadResult"];
export type UploadRecord = S["UploadRecord"];
export type UploadsResponse = S["UploadsResponse"];
export type LlmSetting = S["LlmSetting"];
export type LiveMonitoring = S["LiveMonitoring"];
export type BenchmarkReport = S["BenchmarkReport"];
export type BenchmarkTarget = S["BenchmarkTarget"];
export type ResultFile = S["ResultFile"];
export type MetricAvailability = S["MetricAvailability"];
export type SlaBreach = S["SlaBreach"];
export type LabStatus = S["LabStatus"];
export type LabAction = LabJob["action"];
export type LabJob = S["LabJob"];
export type FaultPlan = S["FaultPlan"];
export type RealVsInjected = S["RealVsInjected"];
export type SourceHealthRow = S["SourceHealthRow"];
export type RephraseRequest = S["RephraseRequest"];
export type RephraseResult = S["RephraseResult"];
export type StreamMessage =
  | HelloMessage
  | FramesMessage
  | EventMessage
  | PredictionsMessage
  | AlertMessage
  | IncidentMessage
  | { type: "pong" };
