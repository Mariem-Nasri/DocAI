/**
 * ExtractFields.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Standalone page to define extraction fields and send them to backend.
 *
 * Users can:
 *   - Add multiple extraction fields with: keyName, keyNameDescription, page, value, score
 *   - Export fields as JSON
 *   - Send all fields to backend in a single JSON array
 */

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import PageHeader from '../components/common/PageHeader'
import FieldExtractor from '../components/upload/FieldExtractor'

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'

export default function ExtractFields() {
  const navigate = useNavigate()
  const [fields, setFields] = useState([])
  const [isLoading, setIsLoading] = useState(false)

  async function handleSubmit() {
    if (fields.length === 0) {
      toast.error('Add at least one field')
      return
    }

    if (!fields.every(f => f.keyName.trim())) {
      toast.error('All fields must have a name')
      return
    }

    setIsLoading(true)
    try {
      const payload = fields.map(({ keyName, keyNameDescription, page, value, score }) => ({
        keyName: keyName.trim(),
        keyNameDescription: keyNameDescription.trim(),
        page: page.trim(),
        value: value.trim(),
        score: score.trim(),
      }))

      const token = localStorage.getItem('token')
      if (!token) {
        toast.error('Session expired — please log in again')
        navigate('/login')
        return
      }

      const response = await fetch(`${API_BASE}/extraction-fields`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const error = await response.json()
        throw new Error(error.detail || `Error ${response.status}`)
      }

      const result = await response.json()
      toast.success(`${fields.length} field(s) sent successfully`)
      console.log('Response:', result)
      setFields([])

    } catch (err) {
      console.error('Submit error:', err)
      if (err.message.includes('Session expired') || err.message.includes('401')) {
        toast.error('Session expired — please log in again')
        navigate('/login')
      } else if (err.message.includes('localhost')) {
        toast.error('Cannot reach the server — make sure the backend is running', { duration: 5000 })
      } else {
        toast.error(err.message || 'Error while sending')
      }
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Define Extractions"
        subtitle="Manually create the fields to extract and send them to the backend"
      />

      <div className="row g-4">
        <div className="col-lg-8">
          <div className="card">
            <div className="card-body">
              <FieldExtractor
                fields={fields}
                onChange={setFields}
                onSubmit={handleSubmit}
                isLoading={isLoading}
              />
            </div>
          </div>
        </div>

        <div className="col-lg-4">
          <div className="card mb-3">
            <div className="card-body">
              <h6 className="card-title mb-3 d-flex align-items-center gap-2">
                <i className="ti ti-info-circle text-info" />
                Usage Guide
              </h6>
              <ul className="small list-unstyled" style={{ color: 'var(--text-secondary)' }}>
                <li className="mb-2">
                  <strong className="text-white">1. Add a field</strong><br/>
                  Click "Add field" to create a new entry
                </li>
                <li className="mb-2">
                  <strong className="text-white">2. Fill in the information</strong><br/>
                  Name (required), description, page, value and score
                </li>
                <li className="mb-2">
                  <strong className="text-white">3. Send the data</strong><br/>
                  Click "Send fields" to transmit everything to the backend
                </li>
                <li>
                  <strong className="text-white">4. Export as JSON</strong><br/>
                  Download the fields to reuse them later
                </li>
              </ul>
            </div>
          </div>

          <div className="card mb-3">
            <div className="card-body">
              <h6 className="card-title mb-2">Output format</h6>
              <code style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                <pre style={{ background: 'rgba(0,0,0,0.2)', padding: 12, borderRadius: 4, overflow: 'auto', maxHeight: 250 }}>
{`[
  {
    "keyName": "Loan Number",
    "keyNameDescription": "",
    "page": "1",
    "value": "",
    "score": "0.95"
  },
  {
    "keyName": "Agreement Date",
    "keyNameDescription": "",
    "page": "2",
    "value": "",
    "score": "0.87"
  }
]`}
                </pre>
              </code>
            </div>
          </div>

          {fields.length > 0 && (
            <div className="card border-success">
              <div className="card-body">
                <h6 className="card-title mb-2 text-success">Fields defined: {fields.length}</h6>
                <div className="small text-muted">
                  <div>✓ {fields.filter(f => f.keyName.trim()).length} with name</div>
                  <div>✓ {fields.filter(f => f.value.trim()).length} with value</div>
                  <div>✓ {fields.filter(f => f.score.trim()).length} with score</div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
