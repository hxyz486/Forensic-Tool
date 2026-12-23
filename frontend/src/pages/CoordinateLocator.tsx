import { useMemo, useState } from 'react'
import { WorkspaceHeader } from '../WorkspaceHeader'
import boundaryData from '../data/china-city-boundaries.json'

interface Props {
  onBack: () => void
}

type BBox = [number, number, number, number]
type Ring = number[][]
type Polygon = Ring[]
type MultiPolygon = Polygon[]

type Region = {
  province: string
  city?: string
  adcode: number
  bbox: BBox
  polygons: MultiPolygon
}

type CoordinateSystem = 'wgs84' | 'gcj02'

type LookupResult =
  | { status: 'empty'; message: string }
  | { status: 'invalid'; message: string }
  | {
      status: 'success' | 'fallback'
      message: string
      province: string
      city: string
      sourceLng: number
      sourceLat: number
      lookupLng: number
      lookupLat: number
      coordinateSystem: CoordinateSystem
    }
  | { status: 'outside'; message: string; sourceLng: number; sourceLat: number; lookupLng: number; lookupLat: number }

const CHINA_LNG_RANGE: BBox = [73, 3, 136, 54]
const MAINLAND_GCJ_RANGE: BBox = [72.004, 0.8293, 137.8347, 55.8271]
const NON_MAINLAND_BBOXES: BBox[] = [
  [113.8, 22.1, 114.6, 22.6],
  [113.45, 22.05, 113.65, 22.25],
  [118.0, 21.7, 122.2, 26.6],
]

const TAIWAN_AREAS = [
  { city: '台北市', lng: 121.5654, lat: 25.033 },
  { city: '新北市', lng: 121.4657, lat: 25.012 },
  { city: '桃园市', lng: 121.3009, lat: 24.9936 },
  { city: '台中市', lng: 120.6736, lat: 24.1477 },
  { city: '台南市', lng: 120.227, lat: 22.9999 },
  { city: '高雄市', lng: 120.3014, lat: 22.6273 },
  { city: '基隆市', lng: 121.7392, lat: 25.1276 },
  { city: '新竹市', lng: 120.9686, lat: 24.8039 },
  { city: '嘉义市', lng: 120.4473, lat: 23.4755 },
  { city: '新竹县', lng: 121.1252, lat: 24.7033 },
  { city: '苗栗县', lng: 120.8214, lat: 24.5602 },
  { city: '彰化县', lng: 120.5161, lat: 24.0518 },
  { city: '南投县', lng: 120.9876, lat: 23.8388 },
  { city: '云林县', lng: 120.4313, lat: 23.7092 },
  { city: '嘉义县', lng: 120.574, lat: 23.4589 },
  { city: '屏东县', lng: 120.62, lat: 22.5495 },
  { city: '宜兰县', lng: 121.753, lat: 24.7021 },
  { city: '花莲县', lng: 121.3542, lat: 23.7569 },
  { city: '台东县', lng: 121.1438, lat: 22.7613 },
  { city: '澎湖县', lng: 119.5664, lat: 23.5697 },
  { city: '金门县', lng: 118.3186, lat: 24.4368 },
  { city: '连江县', lng: 119.9499, lat: 26.1602 },
]

const TAIWAN_HINT_BBOXES: BBox[] = [
  [120.0, 21.8, 122.1, 25.4],
  [119.2, 23.1, 119.8, 23.9],
  [118.1, 24.2, 118.6, 24.6],
  [119.8, 25.9, 120.6, 26.5],
]

const EXAMPLES = [
  { label: '北京', value: '116.4074, 39.9042' },
  { label: '深圳', value: '114.0579, 22.5431' },
  { label: '香港', value: '114.1694, 22.3193' },
  { label: '澳门', value: '113.5439, 22.1987' },
  { label: '台北', value: '121.5654, 25.0330' },
]

const regions = boundaryData as {
  precision: number
  updatedAt: string
  source: string
  provinces: Region[]
  cities: Region[]
}

function parseNumber(value: string) {
  const normalized = value.trim().replace(/[，。]/g, match => (match === '，' ? ',' : '.'))
  if (!normalized) return Number.NaN
  return Number(normalized)
}

function parseCoordinateText(value: string) {
  const matches = value.match(/[+-]?\d+(?:\.\d+)?/g)
  if (!matches || matches.length < 2) return null
  const first = Number(matches[0])
  const second = Number(matches[1])
  if (!Number.isFinite(first) || !Number.isFinite(second)) return null
  const firstLooksLng = first >= CHINA_LNG_RANGE[0] && first <= CHINA_LNG_RANGE[2]
  const secondLooksLat = second >= CHINA_LNG_RANGE[1] && second <= CHINA_LNG_RANGE[3]
  const firstLooksLat = first >= CHINA_LNG_RANGE[1] && first <= CHINA_LNG_RANGE[3]
  const secondLooksLng = second >= CHINA_LNG_RANGE[0] && second <= CHINA_LNG_RANGE[2]
  if (firstLooksLng && secondLooksLat) return { lng: first, lat: second, order: 'lng-lat' }
  if (firstLooksLat && secondLooksLng) return { lng: second, lat: first, order: 'lat-lng' }
  return { lng: first, lat: second, order: 'raw' }
}

function inBBox(lng: number, lat: number, bbox: BBox) {
  return lng >= bbox[0] && lng <= bbox[2] && lat >= bbox[1] && lat <= bbox[3]
}

function pointOnSegment(lng: number, lat: number, a: number[], b: number[]) {
  const cross = (lng - a[0]) * (b[1] - a[1]) - (lat - a[1]) * (b[0] - a[0])
  if (Math.abs(cross) > 1e-10) return false
  const dot = (lng - a[0]) * (lng - b[0]) + (lat - a[1]) * (lat - b[1])
  return dot <= 1e-10
}

function pointInRing(lng: number, lat: number, ring: Ring) {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const a = ring[i]
    const b = ring[j]
    if (pointOnSegment(lng, lat, a, b)) return true
    const intersects = a[1] > lat !== b[1] > lat && lng < ((b[0] - a[0]) * (lat - a[1])) / (b[1] - a[1]) + a[0]
    if (intersects) inside = !inside
  }
  return inside
}

function pointInPolygons(lng: number, lat: number, polygons: MultiPolygon) {
  for (const polygon of polygons) {
    if (!polygon.length || !pointInRing(lng, lat, polygon[0])) continue
    let inHole = false
    for (let index = 1; index < polygon.length; index += 1) {
      if (pointInRing(lng, lat, polygon[index])) {
        inHole = true
        break
      }
    }
    if (!inHole) return true
  }
  return false
}

function transformLat(lng: number, lat: number) {
  let ret = -100 + 2 * lng + 3 * lat + 0.2 * lat * lat + 0.1 * lng * lat + 0.2 * Math.sqrt(Math.abs(lng))
  ret += ((20 * Math.sin(6 * lng * Math.PI) + 20 * Math.sin(2 * lng * Math.PI)) * 2) / 3
  ret += ((20 * Math.sin(lat * Math.PI) + 40 * Math.sin((lat / 3) * Math.PI)) * 2) / 3
  ret += ((160 * Math.sin((lat / 12) * Math.PI) + 320 * Math.sin((lat * Math.PI) / 30)) * 2) / 3
  return ret
}

function transformLng(lng: number, lat: number) {
  let ret = 300 + lng + 2 * lat + 0.1 * lng * lng + 0.1 * lng * lat + 0.1 * Math.sqrt(Math.abs(lng))
  ret += ((20 * Math.sin(6 * lng * Math.PI) + 20 * Math.sin(2 * lng * Math.PI)) * 2) / 3
  ret += ((20 * Math.sin(lng * Math.PI) + 40 * Math.sin((lng / 3) * Math.PI)) * 2) / 3
  ret += ((150 * Math.sin((lng / 12) * Math.PI) + 300 * Math.sin((lng / 30) * Math.PI)) * 2) / 3
  return ret
}

function gcj02ToWgs84(lng: number, lat: number) {
  if (!inBBox(lng, lat, MAINLAND_GCJ_RANGE) || NON_MAINLAND_BBOXES.some(bbox => inBBox(lng, lat, bbox))) return { lng, lat }
  const a = 6378245.0
  const ee = 0.006693421622965943
  let dLat = transformLat(lng - 105, lat - 35)
  let dLng = transformLng(lng - 105, lat - 35)
  const radLat = (lat / 180) * Math.PI
  let magic = Math.sin(radLat)
  magic = 1 - ee * magic * magic
  const sqrtMagic = Math.sqrt(magic)
  dLat = (dLat * 180) / (((a * (1 - ee)) / (magic * sqrtMagic)) * Math.PI)
  dLng = (dLng * 180) / ((a / sqrtMagic) * Math.cos(radLat) * Math.PI)
  return { lng: lng * 2 - (lng + dLng), lat: lat * 2 - (lat + dLat) }
}

function formatCoord(value: number) {
  return value.toFixed(6)
}

function nearestTaiwanCity(lng: number, lat: number) {
  let best = TAIWAN_AREAS[0]
  let bestDistance = Infinity
  const lngScale = Math.cos((lat * Math.PI) / 180)
  for (const item of TAIWAN_AREAS) {
    const dx = (lng - item.lng) * lngScale
    const dy = lat - item.lat
    const distance = dx * dx + dy * dy
    if (distance < bestDistance) {
      best = item
      bestDistance = distance
    }
  }
  return best.city
}

function findRegion(list: Region[], lng: number, lat: number) {
  for (const region of list) {
    if (!inBBox(lng, lat, region.bbox)) continue
    if (pointInPolygons(lng, lat, region.polygons)) return region
  }
  return null
}

function locate(lngText: string, latText: string, coordinateSystem: CoordinateSystem): LookupResult {
  if (!lngText.trim() && !latText.trim()) return { status: 'empty', message: '等待输入坐标' }
  const sourceLng = parseNumber(lngText)
  const sourceLat = parseNumber(latText)
  if (!Number.isFinite(sourceLng) || !Number.isFinite(sourceLat)) return { status: 'invalid', message: '经度和纬度必须是数字' }
  if (sourceLng < -180 || sourceLng > 180 || sourceLat < -90 || sourceLat > 90) return { status: 'invalid', message: '经度范围为 -180 到 180，纬度范围为 -90 到 90' }
  const lookup = coordinateSystem === 'gcj02' ? gcj02ToWgs84(sourceLng, sourceLat) : { lng: sourceLng, lat: sourceLat }
  const city = findRegion(regions.cities, lookup.lng, lookup.lat)
  if (city) {
    return {
      status: 'success',
      message: '已匹配到市级行政区',
      province: city.province,
      city: city.city || city.province,
      sourceLng,
      sourceLat,
      lookupLng: lookup.lng,
      lookupLat: lookup.lat,
      coordinateSystem,
    }
  }
  const province = findRegion(regions.provinces, lookup.lng, lookup.lat)
  if (province?.province === '台湾省' || TAIWAN_HINT_BBOXES.some(bbox => inBBox(lookup.lng, lookup.lat, bbox))) {
    return {
      status: 'success',
      message: '已匹配到台湾县市',
      province: '台湾省',
      city: nearestTaiwanCity(lookup.lng, lookup.lat),
      sourceLng,
      sourceLat,
      lookupLng: lookup.lng,
      lookupLat: lookup.lat,
      coordinateSystem,
    }
  }
  if (province) {
    return {
      status: 'fallback',
      message: '命中省级边界，未命中市级边界',
      province: province.province,
      city: '未匹配到地市级行政区',
      sourceLng,
      sourceLat,
      lookupLng: lookup.lng,
      lookupLat: lookup.lat,
      coordinateSystem,
    }
  }
  return { status: 'outside', message: '未匹配到中国行政区边界', sourceLng, sourceLat, lookupLng: lookup.lng, lookupLat: lookup.lat }
}

async function copyText(value: string) {
  await navigator.clipboard.writeText(value)
}

export default function CoordinateLocator({ onBack }: Props) {
  const [lngText, setLngText] = useState('')
  const [latText, setLatText] = useState('')
  const [quickText, setQuickText] = useState('')
  const [coordinateSystem, setCoordinateSystem] = useState<CoordinateSystem>('wgs84')
  const [copyStatus, setCopyStatus] = useState('')
  const result = useMemo(() => locate(lngText, latText, coordinateSystem), [lngText, latText, coordinateSystem])

  function applyQuickText(value: string) {
    setQuickText(value)
    const parsed = parseCoordinateText(value)
    if (!parsed) return
    setLngText(String(parsed.lng))
    setLatText(String(parsed.lat))
  }

  function clearAll() {
    setLngText('')
    setLatText('')
    setQuickText('')
    setCopyStatus('')
  }

  function resultText() {
    if (result.status !== 'success' && result.status !== 'fallback') return ''
    return `${result.province} ${result.city}`
  }

  async function copyResult() {
    const text = resultText()
    if (!text) return
    await copyText(text)
    setCopyStatus('已复制')
    window.setTimeout(() => setCopyStatus(''), 1200)
  }

  const canCopy = result.status === 'success' || result.status === 'fallback'

  return (
    <div className="jigsaw-page coord-page">
      <WorkspaceHeader legacy={() => <div className="jigsaw-header coord-header">
        <button className="back-btn" onClick={onBack}>返回工具箱</button>
        <div>
          <h2>经纬度定位</h2>
          <p>离线省市反查，覆盖中国大陆、香港、澳门、台湾</p>
        </div>
        <span className="zw-local-badge">纯本地处理</span>
      </div>} />

      <div className="coord-grid">
        <section className="jcard coord-input-panel">
          <div className="coord-panel-title">
            <div><span className="zw-step">IN</span><h3>坐标输入</h3></div>
            <span>{coordinateSystem.toUpperCase()}</span>
          </div>
          <label className="coord-field">
            <span>粘贴坐标</span>
            <textarea
              value={quickText}
              onChange={event => applyQuickText(event.target.value)}
              placeholder="116.4074, 39.9042"
            />
          </label>
          <div className="coord-input-row">
            <label className="coord-field">
              <span>经度</span>
              <input value={lngText} onChange={event => setLngText(event.target.value)} placeholder="114.0579" />
            </label>
            <label className="coord-field">
              <span>纬度</span>
              <input value={latText} onChange={event => setLatText(event.target.value)} placeholder="22.5431" />
            </label>
          </div>
          <div className="coord-system-tabs" role="group" aria-label="坐标系">
            <button className={coordinateSystem === 'wgs84' ? 'active' : ''} type="button" onClick={() => setCoordinateSystem('wgs84')}>WGS-84</button>
            <button className={coordinateSystem === 'gcj02' ? 'active' : ''} type="button" onClick={() => setCoordinateSystem('gcj02')}>GCJ-02</button>
          </div>
          <div className="coord-example-row">
            {EXAMPLES.map(example => (
              <button key={example.label} className="jbtn" type="button" onClick={() => applyQuickText(example.value)}>
                {example.label}
              </button>
            ))}
          </div>
          <div className="coord-actions">
            <button className="jbtn" type="button" onClick={clearAll}>清空</button>
          </div>
        </section>

        <section className={`jcard coord-result-panel ${result.status}`}>
          <div className="coord-panel-title">
            <div><span className="zw-step">OUT</span><h3>定位结果</h3></div>
            <div className="coord-actions">
              <button className="jbtn" type="button" onClick={copyResult} disabled={!canCopy}>复制</button>
            </div>
          </div>
          <div className="coord-status">{copyStatus || result.message}</div>
          <div className="coord-result-list">
            <div>
              <span>省级行政区</span>
              <strong>{canCopy ? result.province : '—'}</strong>
            </div>
            <div>
              <span>市级行政区</span>
              <strong>{canCopy ? result.city : '—'}</strong>
            </div>
            <div>
              <span>原始坐标</span>
              <strong>{'sourceLng' in result ? `${formatCoord(result.sourceLng)}, ${formatCoord(result.sourceLat)}` : '—'}</strong>
            </div>
            <div>
              <span>判定坐标</span>
              <strong>{'lookupLng' in result ? `${formatCoord(result.lookupLng)}, ${formatCoord(result.lookupLat)}` : '—'}</strong>
            </div>
          </div>
        </section>
      </div>

      <section className="jcard coord-data-panel">
        <div className="coord-panel-title">
          <div><span className="zw-step">DB</span><h3>离线数据</h3></div>
          <span>{regions.cities.length} 市级 / {regions.provinces.length} 省级</span>
        </div>
        <div className="coord-data-grid">
          <div><span>边界精度</span><strong>{regions.precision} 位小数</strong></div>
          <div><span>数据日期</span><strong>{regions.updatedAt}</strong></div>
          <div><span>输出范围</span><strong>省、市</strong></div>
          <div><span>运行方式</span><strong>离线本地</strong></div>
        </div>
      </section>
    </div>
  )
}
