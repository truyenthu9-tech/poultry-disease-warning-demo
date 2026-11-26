import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import booleanPointInPolygon from '@turf/boolean-point-in-polygon'
import apiClient from '../apiClient'

const cache = new Map()
const loadingMessage = 'Đang tải ranh giới hành chính…'

function contains(boundaries, { longitude, latitude }) {
  return Number.isFinite(longitude) && Number.isFinite(latitude)
    && boundaries.features.every((feature) => booleanPointInPolygon([longitude, latitude], feature))
}

export default function useAdministrativeLocation(form, setForm, enabled = true) {
  const params = new URLSearchParams({ province: form.province || '' })
  if (form.commune) params.set('commune', form.commune)
  const key = params.toString()
  const [result, setResult] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [rejectedKey, setRejectedKey] = useState(null)
  const [lastPick, setLastPick] = useState(null)
  const [lookup, setLookup] = useState(null)
  const request = useRef(null)
  const lookupKey = JSON.stringify([key, form.address, form.hamlet, enabled])
  const selection = result?.key === key ? result : null
  const boundary = form.province ? selection?.boundary : null
  const outside = form.commune
    ? 'Vị trí được chọn nằm ngoài địa giới hành chính của xã/phường đã chọn.'
    : 'Vị trí được chọn nằm ngoài địa giới hành chính của tỉnh/thành phố đã chọn.'
  const point = form.latitude !== '' && form.longitude !== ''
    ? { latitude: Number(form.latitude), longitude: Number(form.longitude) }
    : null
  const valid = boundary && point && contains(boundary, point)

  useLayoutEffect(() => {
    setLookup(null)
    return () => { request.current = null }
  }, [lookupKey, boundary])

  useEffect(() => {
    setRejectedKey(null)
    setLastPick(null)
    if (!form.province) return
    let active = true
    if (!cache.has(key)) {
      cache.set(key, apiClient.get('/administrative-boundaries?' + key).catch((error) => {
        cache.delete(key)
        throw error
      }))
    }
    cache.get(key).then((boundary) => {
      if (!active) return
      setForm((current) => {
        if (current.province !== form.province || current.commune !== form.commune
          || current.latitude === '' || current.longitude === '') return current
        const point = { latitude: Number(current.latitude), longitude: Number(current.longitude) }
        return contains(boundary, point) ? current : { ...current, latitude: '', longitude: '' }
      })
      setResult({ key, boundary })
    }).catch((error) => {
      if (active) setResult({ key, error: error.message })
    })
    return () => { active = false }
  }, [key, form.province, form.commune, setForm, attempt])

  const status = !form.province ? 'Chọn tỉnh/thành phố trước khi chọn tọa độ.'
    : selection?.error || (!boundary ? loadingMessage : '')

  const setCoordinate = (field) => (event) => {
    const value = event.target.value
    request.current = null
    setLookup(null)
    if (valid) setLastPick({ key, point })
    setRejectedKey(null)
    setForm((current) => ({ ...current, [field]: value }))
  }

  const applyPoint = (location) => {
    setRejectedKey(null)
    setLastPick({ key, point: location })
    setForm((current) => ({
      ...current, latitude: String(location.latitude), longitude: String(location.longitude),
    }))
  }

  const canSearch = Boolean(enabled && boundary && form.commune && (form.address?.trim() || form.hamlet?.trim()))
  const search = async () => {
    if (!canSearch || request.current) return
    const pending = {}
    request.current = pending
    setLookup({ key: lookupKey, pending: true })
    try {
      const found = await apiClient.post('/geocoding', {
        address: form.address || '', hamlet: form.hamlet || '',
        commune: form.commune, province: form.province,
      })
      if (request.current !== pending) return
      if (!found || !contains(boundary, found.location)) {
        setLookup({ key: lookupKey, message: 'Không tìm thấy vị trí phù hợp trong xã/phường đã chọn.' })
        return
      }
      applyPoint(found.location)
      setLookup({
        key: lookupKey, found,
        focus: { center: [found.location.latitude, found.location.longitude], zoom: found.match === 'house_number' ? 18 : 16 },
      })
    } catch (error) {
      if (request.current === pending) setLookup({ key: lookupKey, message: error.message })
    } finally {
      if (request.current === pending) request.current = null
    }
  }
  const currentLookup = lookup?.key === lookupKey ? lookup : null

  return {
    boundary,
    focus: currentLookup?.focus,
    geocoding: { canSearch, search, result: currentLookup },
    picked: valid ? point : boundary && lastPick?.key === key ? lastPick.point : null,
    status: status || (rejectedKey === key || (point && !valid) ? outside : ''),
    retry: selection?.error ? () => { setResult(null); setAttempt((value) => value + 1) } : null,
    validate: () => status || (!point ? 'Vui lòng nhập hoặc ghim tọa độ.' : !valid ? outside : ''),
    setCoordinate,
    onPick: (location) => {
      if (!boundary) return
      if (!contains(boundary, location)) {
        setRejectedKey(key)
        return
      }
      request.current = null
      setLookup(null)
      applyPoint(location)
    },
  }
}
