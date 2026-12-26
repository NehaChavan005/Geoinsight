import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { MapPin, Search } from 'lucide-react';
import { fetchStates, fetchDistrictsByState } from '../services/apiClient';

export default function DistrictPicker({
  isLightMode,
  value = 'Kamrup',
  onChange,
  stateId = 'IN-AS',
  onStateChange,
  onStateNameChange,
}) {
  const [states, setStates] = useState([]);
  const [districts, setDistricts] = useState([]);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [selectedStateId, setSelectedStateId] = useState(stateId);
  const [selectedDistrict, setSelectedDistrict] = useState(value);
  const dropdownRef = useRef(null);

  useEffect(() => {
    fetchStates()
      .then(setStates)
      .catch((error) => console.warn('Could not load states/UTs:', error));
  }, []);

  useEffect(() => {
    setSelectedDistrict(value);
  }, [value]);

  useEffect(() => {
    setSelectedStateId(stateId);
  }, [stateId]);

  useEffect(() => {
    if (!selectedStateId) return;
    fetchDistrictsByState(selectedStateId)
      .then((items) => {
        setDistricts(items);
        if (items.length > 0) {
          const preferred = selectedStateId === 'IN-AS'
            ? items.find((item) => item.name === 'Kamrup') || items[0]
            : items[0];
          setSelectedDistrict(preferred.name);
          onChange?.(preferred.name);
        }
      })
      .catch((error) => console.warn('Could not load districts:', error));
  }, [selectedStateId]);

  useEffect(() => {
    function handleClickOutside(event) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) setOpen(false);
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const selectedState = states.find((item) => item.id === selectedStateId);
  const filteredDistricts = districts.filter((item) =>
    item.name.toLowerCase().includes(search.toLowerCase())
  );

  const selectState = (item) => {
    setSelectedStateId(item.id);
    onStateChange?.(item.id);
    onStateNameChange?.(item.name);
  };

  const selectDistrict = (item) => {
    setSelectedDistrict(item.name);
    onChange?.(item.name);
    setOpen(false);
  };

  const textPrimary = isLightMode ? 'text-slate-800' : 'text-white';
  const textSecondary = isLightMode ? 'text-slate-500' : 'text-slate-400';
  const panel = isLightMode
    ? 'bg-white/95 border border-sky-100 shadow-[0_8px_30px_rgba(14,165,233,0.15)]'
    : 'bg-slate-900/95 border border-white/10 shadow-[0_15px_50px_rgba(0,0,0,0.8)]';

  return (
    <div className="relative z-[99999] flex-1 min-w-[240px]" ref={dropdownRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex items-center gap-2.5 w-full text-left group"
      >
        <div className={`p-2 rounded-lg ${isLightMode ? 'bg-sky-50 text-cyan-500' : 'bg-white/5 text-cyan-400'}`}>
          <MapPin size={18} />
        </div>
        <div className="flex-1 min-w-0">
          <p className={`block text-[10px] uppercase tracking-widest mb-0.5 ${textSecondary}`}>India: State/UT to District</p>
          <p className={`font-bold leading-none truncate ${textPrimary}`}>
            {selectedDistrict}
            <span className="font-normal text-sm opacity-80">, {selectedState?.name || 'Assam'}</span>
          </p>
        </div>
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: 10, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 10, scale: 0.98 }}
            className={`absolute top-full left-0 mt-3 w-[580px] max-w-[calc(100vw-2rem)] rounded-2xl p-3 z-[99999] ${panel}`}
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <p className={`text-[10px] uppercase tracking-widest px-2 mb-2 ${textSecondary}`}>State / Union Territory</p>
                <div className="max-h-72 overflow-y-auto pr-1">
                  {states.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => selectState(item)}
                      className={`w-full text-left px-3 py-2 rounded-lg text-sm mb-1 ${
                        selectedStateId === item.id
                          ? 'bg-cyan-500 text-white'
                          : isLightMode ? 'hover:bg-sky-50 text-slate-700' : 'hover:bg-white/10 text-slate-300'
                      }`}
                    >
                      {item.name}
                      <span className="ml-1 opacity-70">({item.administrative_type})</span>
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <p className={`text-[10px] uppercase tracking-widest px-2 mb-2 ${textSecondary}`}>District</p>
                <label className={`flex items-center gap-2 px-3 mb-2 rounded-lg border ${isLightMode ? 'border-sky-100 bg-sky-50' : 'border-white/10 bg-white/5'}`}>
                  <Search size={14} className={textSecondary} />
                  <input
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Search district"
                    className={`w-full py-2 bg-transparent outline-none text-sm ${textPrimary}`}
                  />
                </label>
                <div className="max-h-64 overflow-y-auto pr-1">
                  {filteredDistricts.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => selectDistrict(item)}
                      className={`w-full text-left px-3 py-2 rounded-lg text-sm mb-1 ${
                        selectedDistrict === item.name
                          ? 'bg-cyan-500/20 border border-cyan-500/40 text-cyan-500'
                          : isLightMode ? 'hover:bg-sky-50 text-slate-700' : 'hover:bg-white/10 text-slate-300'
                      }`}
                    >
                      {item.name}
                    </button>
                  ))}
                  {filteredDistricts.length === 0 && (
                    <p className={`px-3 py-4 text-sm ${textSecondary}`}>No districts found.</p>
                  )}
                </div>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
