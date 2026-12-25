import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Search,
  MapPin,
  Building2,
  Clock,
  ShieldCheck,
  Eye,
  X,
  Scale
} from 'lucide-react';
import VerifiedBadge from '../components/VerifiedBadge';
import { useAuth } from '../auth/AuthContext';
import { searchLawyers, getLawyerDetail } from '../api/lawyers';
import { BookingFormModal } from './client/appointments';

const getLawyerId = (lawyer) =>
  lawyer.id ?? lawyer.lawyer_id ?? lawyer.user_id ?? lawyer.user?.id;

export default function Lawyers({ onNavigate }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [lawyers, setLawyers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedDistrict, setSelectedDistrict] = useState('');
  const [selectedCourt, setSelectedCourt] = useState('');

  // Selected lawyer detail modal & booking modal
  const [selectedLawyer, setSelectedLawyer] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [bookingLawyer, setBookingLawyer] = useState(null);

  const fetchLawyers = async (
    filters = { q: searchQuery, district: selectedDistrict, court: selectedCourt }
  ) => {
    setLoading(true);
    setError(null);
    try {
      const data = await searchLawyers(filters);
      setLawyers(Array.isArray(data) ? data : data.results || []);
    } catch (err) {
      setError('Unable to fetch lawyers list. Make sure backend service is running.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLawyers();
  }, [selectedDistrict, selectedCourt]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    fetchLawyers();
  };

  const handleResetFilters = () => {
    setSearchQuery('');
    setSelectedDistrict('');
    setSelectedCourt('');
    fetchLawyers({ q: '', district: '', court: '' });
  };

  const handleOpenDetail = async (lawyerId) => {
    if (!lawyerId) {
      alert('This advocate has no ID in the API response.');
      return;
    }
    setDetailLoading(true);
    try {
      const detail = await getLawyerDetail(lawyerId);
      setSelectedLawyer(detail);
    } catch (err) {
      alert('Could not load advocate details.');
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div style={{ padding: '2.5rem 0 4rem' }}>
      <div className="container">
        {/* Header */}
        <div style={{ marginBottom: '2rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--amber)', fontSize: '0.85rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            <Scale size={18} />
            <span>Official Advocate Directory</span>
          </div>
          <h1 style={{ fontSize: '2.25rem', fontWeight: 800, color: 'var(--tx)', letterSpacing: '-0.02em', marginTop: '0.35rem' }}>
            Find Verified Legal Advocates
          </h1>
          <p style={{ color: 'var(--mut)', fontSize: '0.95rem', maxWidth: '750px', marginTop: '0.35rem' }}>
            Connect with verified advocates practicing in the Supreme Court, High Court Division, and District Courts of Bangladesh.
          </p>
        </div>

        {/* Verification Guarantee Banner */}
        <div
          style={{
            background: 'linear-gradient(135deg, #ecfdf5 0%, #f0fdfa 100%)',
            border: '1px solid var(--amber)',
            borderRadius: '12px',
            padding: '1rem 1.25rem',
            marginBottom: '2rem',
            display: 'flex',
            alignItems: 'center',
            gap: '1rem',
          }}
        >
          <div
            style={{
              width: 44,
              height: 44,
              borderRadius: '10px',
              backgroundColor: 'var(--amber)',
              color: '#ffffff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <ShieldCheck size={24} />
          </div>
          <div>
            <div style={{ fontSize: '0.9rem', fontWeight: 700, color: 'var(--amber)' }}>
              Verified advocates only
            </div>
            <div style={{ fontSize: '0.825rem', color: 'var(--amber)', lineHeight: 1.4, marginTop: '2px' }}>
              Only advocates whose National ID and Bar Council Sanad have been verified by platform
              administrators appear with the LawAid Verified Badge.
            </div>
          </div>
        </div>

        {/* Search & Filters */}
        <form onSubmit={handleSearchSubmit} className="search-bar-wrapper">
          <div className="search-input-field">
            <input
              type="text"
              className="form-control"
              placeholder="Search by advocate name, specialty, or keywords..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          <div style={{ minWidth: '160px' }}>
            <select
              className="form-control"
              value={selectedDistrict}
              onChange={(e) => setSelectedDistrict(e.target.value)}
            >
              <option value="">All Districts</option>
              <option value="Dhaka">Dhaka</option>
              <option value="Chattogram">Chattogram</option>
              <option value="Sylhet">Sylhet</option>
              <option value="Rajshahi">Rajshahi</option>
              <option value="Khulna">Khulna</option>
            </select>
          </div>

          <button type="submit" className="btn btn-primary" style={{ padding: '0.65rem 1.25rem' }}>
            <Search size={16} />
            <span>Search</span>
          </button>
        </form>

        {/* Loading state */}
        {loading && (
          <div style={{ textAlign: 'center', padding: '4rem 0' }}>
            <div className="spinner" style={{ borderColor: 'var(--amber)', borderTopColor: 'transparent', width: '2rem', height: '2rem', margin: '0 auto 1rem' }} />
            <p style={{ color: 'var(--mut)' }}>Querying verified advocate registry...</p>
          </div>
        )}

        {/* Error state */}
        {error && (
          <div className="alert alert-danger" style={{ marginBottom: '2rem' }}>
            <span>{error}</span>
          </div>
        )}

        {/* Lawyer Cards Grid */}
        {!loading && !error && lawyers.length > 0 && (
          <div className="lawyer-grid">
            {lawyers.map((lawyer) => {
              const lawyerId = getLawyerId(lawyer);

              return (
                <div key={lawyerId ?? lawyer.bar_council_no} className="lawyer-card">
                  <div className="lawyer-card-header">
                    <div className="lawyer-avatar">
                      {lawyer.full_name ? lawyer.full_name.charAt(0) : 'A'}
                    </div>
                    <div style={{ flex: 1 }}>
                      <div className="lawyer-name">
                        <span>{lawyer.full_name}</span>
                        {lawyer.is_verified && (
                          <VerifiedBadge
                            badgeInfo={lawyer.badge}
                            sanadNumber={lawyer.bar_council_no}
                            size="sm"
                          />
                        )}
                      </div>
                      <div className="lawyer-headline">
                        {lawyer.headline || 'Advocate'}
                      </div>
                    </div>
                  </div>

                  <div className="lawyer-meta">
                    <div className="lawyer-meta-item">
                      <Scale size={15} color="var(--amber)" />
                      <span><strong>Bar Sanad:</strong> {lawyer.bar_council_no}</span>
                    </div>
                    <div className="lawyer-meta-item">
                      <Building2 size={15} color="var(--amber)" />
                      <span><strong>Court:</strong> {lawyer.primary_court_name || 'Not specified'}</span>
                    </div>
                    <div className="lawyer-meta-item">
                      <Clock size={15} color="var(--amber)" />
                      <span><strong>Experience:</strong> {lawyer.years_experience} years</span>
                    </div>
                    <div className="lawyer-meta-item">
                      <MapPin size={15} color="var(--amber)" />
                      <span><strong>Location:</strong> {lawyer.district || 'Not specified'}</span>
                    </div>
                  </div>

                  {/* Practice Areas */}
                  {lawyer.practice_areas && lawyer.practice_areas.length > 0 && (
                    <div className="practice-tags">
                      {lawyer.practice_areas.map((area, idx) => (
                        <span key={idx} className="tag-item">
                          {typeof area === 'string' ? area : area.name_en}
                        </span>
                      ))}
                    </div>
                  )}

                  <div style={{ marginTop: 'auto', paddingTop: '1rem', borderTop: '1px solid var(--line)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div style={{ fontSize: '0.8rem', color: 'var(--ok)', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '4px' }}>
                      {lawyer.is_verified && (
                        <>
                          <ShieldCheck size={14} /> Bar Verified
                        </>
                      )}
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleOpenDetail(lawyerId)}
                      disabled={detailLoading}
                    >
                      <Eye size={14} />
                      <span>View Profile</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Empty state */}
        {!loading && !error && lawyers.length === 0 && (
          <div
            style={{
              textAlign: 'center',
              padding: '4rem 1.5rem',
              background: 'var(--card)',
              borderRadius: '16px',
              border: '1px solid var(--line)',
            }}
          >
            <Scale size={48} color="var(--mut)" style={{ margin: '0 auto 1rem' }} />
            <h3 style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--tx)' }}>
              No Verified Advocates Found
            </h3>
            <p style={{ color: 'var(--mut)', fontSize: '0.9rem', maxWidth: '480px', margin: '0.5rem auto 1.5rem' }}>
              No approved lawyers match your search. Try different keywords or reset the filters.
            </p>
            <button type="button" className="btn btn-secondary" onClick={handleResetFilters}>
              Reset Filters
            </button>
          </div>
        )}

        {/* Detail Modal */}
        {selectedLawyer && (
          <div className="modal-overlay" onClick={() => setSelectedLawyer(null)}>
            <div className="modal-content" onClick={(e) => e.stopPropagation()}>
              <div className="modal-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <h3 style={{ fontSize: '1.3rem', fontWeight: 800, color: 'var(--tx)' }}>
                    {selectedLawyer.full_name}
                  </h3>
                  {selectedLawyer.is_verified && (
                    <VerifiedBadge badgeInfo={selectedLawyer.badge} size="md" />
                  )}
                </div>
                <button
                  type="button"
                  className="modal-close"
                  onClick={() => setSelectedLawyer(null)}
                  title="Close"
                >
                  <X size={20} />
                </button>
              </div>

              <div style={{ marginBottom: '1.5rem' }}>
                <div style={{ color: 'var(--amber)', fontWeight: 600, fontSize: '0.95rem', marginBottom: '0.5rem' }}>
                  {selectedLawyer.headline}
                </div>
                <p style={{ color: 'var(--tx)', fontSize: '0.9rem', lineHeight: 1.6 }}>
                  {selectedLawyer.bio || 'No biography provided.'}
                </p>
              </div>

              <div style={{ background: 'var(--bg2)', padding: '1rem', borderRadius: '10px', border: '1px solid var(--line)', marginBottom: '1.5rem', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem', fontSize: '0.85rem' }}>
                <div>
                  <span style={{ color: 'var(--mut)' }}>Bar Sanad No:</span>
                  <div style={{ fontWeight: 700, fontFamily: 'monospace', color: 'var(--tx)' }}>{selectedLawyer.bar_council_no}</div>
                </div>
                <div>
                  <span style={{ color: 'var(--mut)' }}>Bar Association:</span>
                  <div style={{ fontWeight: 700, color: 'var(--tx)' }}>{selectedLawyer.bar_association || 'Not specified'}</div>
                </div>
                <div>
                  <span style={{ color: 'var(--mut)' }}>Primary Court:</span>
                  <div style={{ fontWeight: 700, color: 'var(--tx)' }}>{selectedLawyer.primary_court_name || 'Not specified'}</div>
                </div>
                <div>
                  <span style={{ color: 'var(--mut)' }}>Experience:</span>
                  <div style={{ fontWeight: 700, color: 'var(--tx)' }}>{selectedLawyer.years_experience} Years</div>
                </div>
                <div style={{ gridColumn: 'span 2' }}>
                  <span style={{ color: 'var(--mut)' }}>Chamber Address:</span>
                  <div style={{ fontWeight: 600, color: 'var(--tx)' }}>{selectedLawyer.chamber_address || 'Not specified'}</div>
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setSelectedLawyer(null)}
                >
                  Close
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    if (!user) {
                      navigate('/login');
                      return;
                    }
                    if (user.role !== 'client') {
                      alert('Only client accounts can book consultations.');
                      return;
                    }
                    const target = selectedLawyer;
                    setSelectedLawyer(null);
                    setBookingLawyer(target);
                  }}
                >
                  Book Consultation
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Booking Form Modal (opened from a verified lawyer profile) */}
        {bookingLawyer && (
          <BookingFormModal
            lawyer={bookingLawyer}
            onClose={() => setBookingLawyer(null)}
            onBooked={() => {
              setBookingLawyer(null);
              navigate('/client/appointments');
            }}
          />
        )}
      </div>
    </div>
  );
}