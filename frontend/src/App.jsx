import {useCallback, useEffect, useState} from 'react';
import {BrowserRouter, Navigate, Route, Routes, useNavigate} from 'react-router-dom';
import {authApi} from './features/auth/authApi';
import {LoginPage, SetupPage} from './features/auth/AuthPage';
import {SessionStatus} from './features/auth/SessionScreen';
import AdminLayout from './layouts/AdminLayout';
import './styles/base.css';
import PwaControls from './pwa/PwaControls';

// Reservix required entry update v1
function AdmittedPanel({user,onLogout,onAdmit}) {
  useEffect(()=>{onAdmit(true);},[onAdmit]);
  return <AdminLayout key={user.id} user={user} onLogout={onLogout}/>;
}

function AppContent() {
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
  const [admitted,setAdmitted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [setupComplete,setSetupComplete] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    authApi.me(controller.signal).then(profile => {
      if (!controller.signal.aborted) { setUser(profile); setLoading(false); }
    }).catch(err => {
      if (!controller.signal.aborted) { setError(err.message); setLoading(false); }
    });
    return () => controller.abort();
  }, [retry]);
  function onLogin(profile) { setUser(profile); setSetupComplete(false); navigate('/', {replace:true}); }
  const onLogout = useCallback(() => { setAdmitted(false); setUser(null); setSetupComplete(false); }, []);
  function onSetup() { setSetupComplete(true); navigate('/login',{replace:true}); }
  return <PwaControls mandatory={!user || !admitted}>{blocked=>{
  if (loading || error) return <SessionStatus error={error} retry={()=>setRetry(value=>value+1)}/>;
  return <Routes>
    <Route path="/login" element={user ? <Navigate to="/" replace/> : <LoginPage onLogin={onLogin} setupComplete={setupComplete}/>}/>
    <Route path="/setup-password" element={user ? <Navigate to="/" replace/> : <SetupPage onComplete={onSetup}/>}/>
    <Route path="/*" element={user ? (blocked ? <div role="status">Provjera verzije aplikacije…</div> : <AdmittedPanel user={user} onLogout={onLogout} onAdmit={setAdmitted}/>) : <Navigate to="/login" replace/>}/>
  </Routes>;
  }}</PwaControls>;
}

export default function App() { return <BrowserRouter><AppContent/></BrowserRouter>; }
