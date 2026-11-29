export type BicycleStatus = 'Available' | 'In use' | 'Maintenance'
export type AppRole = 'student' | 'admin'

export interface Bicycle {
  id: string
  qrCodeId?: string
  label: string
  location: string
  lastUpdated: string
  zoneId: string | null
  status: BicycleStatus
  color: string
}

export interface Ride {
  id: string
  bicycleId: string
  startLocation: string
  endLocation: string
  date: string
  duration: string
  distance: string
  status: 'Completed' | 'Active'
}

export interface ProblemReport {
  id: string
  bicycleId: string
  issue: string
  description?: string
  location: string
  status: 'Open' | 'In progress' | 'Resolved' | 'Rejected'
  reportedAt: string
}

export interface UserProfile {
  id: string
  full_name: string | null
  roll_number: string | null
  role: AppRole
  account_status: 'active' | 'suspended'
  created_at: string
  email?: string | null
  /** 'guest' = temporary access that ends at expires_at. IIT Ropar users are 'institutional' and never expire. */
  user_type?: 'institutional' | 'guest'
  expires_at?: string | null
}

export interface RideCoordinates {
  latitude: number
  longitude: number
}

export interface ParkingZoneInfo {
  id: string
  name: string
  latitude: number
  longitude: number
  radius_meters: number
  is_active: boolean
}

export interface ActiveRide {
  rideId: string
  bicycleId: string
  startedAt: number
}
