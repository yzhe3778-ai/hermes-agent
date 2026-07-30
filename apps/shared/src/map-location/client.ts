import type { CreateMapLocationScanInput, MapLocationHealth, MapLocationScan } from './types'

export interface MapLocationClient {
  createScan(input: CreateMapLocationScanInput): Promise<MapLocationScan>
  getHealth(): Promise<MapLocationHealth>
  getScan(scanId: string): Promise<MapLocationScan>
}
