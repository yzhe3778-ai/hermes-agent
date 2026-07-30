export type MapLocationBusinessType = 'tea_drink' | 'light_meal'
export type MapEvidenceKind = 'calculated' | 'manual' | 'missing' | 'observed' | 'proxy'
export type MapEvidenceStatus = 'available' | 'incomplete' | 'unavailable'

export interface MapLocationHealth {
  capabilities: {
    actualFootfall: boolean
    geocoding: boolean
    nearbyPlaces: boolean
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
  address: string
  budget?: MapLocationBudgetInput
  businessType: MapLocationBusinessType
  city?: string
}

export interface MapLocationPoi {
  address: string
  distanceMeters: null | number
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
  }
  locationProfile: {
    basis: string
    id: string
    label: string
  }
  onsiteChecklist: string[]
  scorecard: MapLocationScorecard
  status: 'failed' | 'partial' | 'ready'
}
