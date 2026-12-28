import {useEffect, useState} from 'react';
import {BrowserRouter, Navigate, Route, Routes, useNavigate} from 'react-router-dom';
import {authApi} from './features/auth/authApi';
import {LoginPage, SetupPage} from './features/auth/AuthPage';
import {SessionScreen, SessionStatus} from './features/auth/SessionScreen';
import './styles/base.css';

function AppContent() {
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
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
  function onLogout() { setUser(null); setSetupComplete(false); navigate('/login',{replace:true}); }
  function onSetup() { setSetupComplete(true); navigate('/login',{replace:true}); }
  if (loading || error) return <SessionStatus error={error} retry={()=>setRetry(value=>value+1)}/>;
  return <Routes>
    <Route path="/login" element={user ? <Navigate to="/" replace/> : <LoginPage onLogin={onLogin} setupComplete={setupComplete}/>}/>
    <Route path="/setup-password" element={user ? <Navigate to="/" replace/> : <SetupPage onComplete={onSetup}/>}/>
    <Route path="/" element={user ? <SessionScreen user={user} onLogout={onLogout}/> : <Navigate to="/login" replace/>}/>
    <Route path="*" element={<Navigate to={user ? '/' : '/login'} replace/>}/>
  </Routes>;
}

export default function App() { return <BrowserRouter><AppContent/></BrowserRouter>; }
