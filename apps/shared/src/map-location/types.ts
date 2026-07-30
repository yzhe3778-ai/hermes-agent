export type MapLocationBusinessType = 'tea_drink' | 'light_meal'
export type MapEvidenceKind = 'calculated' | 'manual' | 'missing' | 'observed' | 'proxy'
export type MapEvidenceStatus = 'available' | 'incomplete' | 'unavailable'

export interface MapLocationHealth {
  capabilities: {
    actualFootfall: boolean
    geocoding: boolean
    interactiveMap: boolean
    nearbyPlaces: boolean
    panorama: boolean
    reachability: boolean
    traffic: boolean
    weather: boolean
  }
  configured: boolean
  message: string
  provider: 'baidu-web-api'
}

export interface MapLocationBudgetInput {
  depositMonths?: number
  equipmentCost?: number
  fitOutCost?: number
  grossMarginRate?: number
  initialInventoryCost?: number
  licenceAndServiceCost?: number
  monthlyOtherFixedCost?: number
  monthlyRent?: number
  monthlyStaffCost?: number
  openingMarketingCost?: number
  operatingDaysPerMonth?: number
  prepaidRentMonths?: number
  transferFee?: number
  unitPrice?: number
  workingCapital?: number
}

export interface CreateMapLocationScanInput {
  address?: string
  budget?: MapLocationBudgetInput
  businessType: MapLocationBusinessType
  city?: string
  latitude?: number
  longitude?: number
}

export interface MapLocationPoi {
  address: string
  categoryId: string
  distanceMeters: null | number
  latitude: null | number
  longitude: null | number
  name: string
  uid: string
}

export interface MapLocationCategory {
  count: null | number
  evidenceId: string
  id: string
  label: string
  pois: MapLocationPoi[]
  status: MapEvidenceStatus
}

export interface MapLocationEvidence {
  capturedAt: string
  id: string
  kind: MapEvidenceKind
  label: string
  scope: string
  source: string
  status: MapEvidenceStatus
  summary: string
}

export interface MapLocationDimension {
  id: string
  label: string
  score: null | number
  weight: number
}

export interface MapLocationCapabilityResult {
  capturedAt: string | null
  message?: string
  status: MapEvidenceStatus
}

export interface MapLocationTraffic extends MapLocationCapabilityResult {
  description?: string
  evaluation?: {
    description: string
    status: number | null
  }
  roads?: Array<{
    congestionDistanceMeters: null | number
    name: string
    speedKph: null | number
    status: null | number
  }>
  trend?: 'congested' | 'smooth' | 'unknown'
}

export interface MapLocationWeather extends MapLocationCapabilityResult {
  current?: {
    humidity: null | number
    temperatureCelsius: null | number
    text: string
    windClass: string
    windDirection: string
  }
  forecasts?: Array<{
    date: string
    highCelsius: null | number
    lowCelsius: null | number
    textDay: string
    textNight: string
  }>
  locationName?: string
}

export interface MapLocationReachabilityItem {
  distanceMeters: null | number
  durationMinutes: null | number
  latitude: null | number
  longitude: null | number
  name: string
  poiUid: string
}

export interface MapLocationReachability extends MapLocationCapabilityResult {
  bus?: MapLocationReachabilityItem
  parking?: MapLocationReachabilityItem
  subway?: MapLocationReachabilityItem
  transit?: MapLocationReachabilityItem
}

export interface MapLocationHardGate {
  detail: string
  id: string
  label: string
  passed: boolean
}

export interface MapLocationCapital {
  allocation: Array<{
    amount: number
    id: string
    label: string
    percentage: number
  }>
  cashBufferMonths: number
  dailyBreakEvenOrders: null | number
  dailyBreakEvenRevenue: number
  monthlyBreakEvenRevenue: number
  monthlyFixedCost: number
  openingCapital: number
}

export interface MapLocationScorecard {
  allHardGatesPassed: boolean
  capital: MapLocationCapital | null
  confidence: number
  decision: 'conditional' | 'needs_evidence' | 'recommend'
  dimensions: MapLocationDimension[]
  hardGates: MapLocationHardGate[]
  missingInputs: string[]
  overallScore: number
}

export interface MapLocationScan {
  aiPrompt: string
  businessType: MapLocationBusinessType
  categories: MapLocationCategory[]
  evidence: MapLocationEvidence[]
  generatedAt: string
  id: string
  location: {
    address: string
    city: null | string
    comprehension: number
    confidence: number
    latitude: number
    level: string
    longitude: number
    precise: boolean
    source: 'address' | 'map_click'
    userConfirmed: boolean
  }
  locationProfile: {
    basis: string
    id: string
    label: string
  }
  onsiteChecklist: string[]
  reachability?: MapLocationReachability
  scorecard: MapLocationScorecard
  status: 'failed' | 'partial' | 'ready'
  traffic?: MapLocationTraffic
  weather?: MapLocationWeather
}

export interface MapLocationCandidate {
  id: string
  label: 'A' | 'B' | 'C'
  scan: MapLocationScan
}

export interface MapLocationMapBootstrap {
  available: boolean
  message: string
  serviceHost?: string
  version: '4.0'
}
