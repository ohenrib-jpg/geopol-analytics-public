"""
Démonstration simple des nouveaux services SDR réels

Ce script teste les fonctionnalités réelles sans utiliser unittest
"""

import asyncio
import logging
import numpy as np
from datetime import datetime

# Configuration du logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


async def demo_websocket_client():
    """
    Démonstration du WebSDRClient (WebSocket OpenWebRX)
    """
    logger.info("=" * 60)
    logger.info("DÉMO 1: WebSDRClient - Connexion WebSocket OpenWebRX")
    logger.info("=" * 60)

    try:
        from Flask.sdr.services.websdr_client import WebSDRClient, create_websdr_client

        # 1. Créer un client
        logger.info("1. Création du client...")
        client = create_websdr_client()
        logger.info(f"   Serveur: {client.server_config['name']}")
        logger.info(f"   URL: {client.server_config['http_url']}")

        # 2. Tester la connexion HTTP
        logger.info("\n2. Test connexion HTTP...")
        http_ok = await client.test_connection_http()

        if http_ok:
            logger.info("   ✅ Serveur HTTP accessible")
        else:
            logger.info("   ⚠️  Serveur HTTP non accessible (timeout ou erreur)")

        # 3. Scanner tous les serveurs
        logger.info("\n3. Scan des serveurs publics...")
        servers = await client.scan_all_public_servers()

        online_count = sum(1 for s in servers if s['online'])
        logger.info(f"   Serveurs testés: {len(servers)}")
        logger.info(f"   Serveurs en ligne: {online_count}")

        for server in servers:
            status = "ONLINE" if server['online'] else "OFFLINE"
            logger.info(f"   - {server['name']}: {status}")

        logger.info("\n✅ DÉMO WebSDRClient terminée")
        return True

    except Exception as e:
        logger.error(f"❌ Erreur démo WebSocket: {e}")
        import traceback
        traceback.print_exc()
        return False


async def demo_fft_processor():
    """
    Démonstration du FFTRealProcessor
    """
    logger.info("\n" + "=" * 60)
    logger.info("DÉMO 2: FFTRealProcessor - Calcul FFT réel avec scipy")
    logger.info("=" * 60)

    try:
        from Flask.sdr.services.fft_processor import (
            FFTRealProcessor, create_fft_processor, generate_test_signal
        )

        # 1. Générer un signal de test
        logger.info("1. Génération d'un signal de test (1000 Hz + bruit)...")
        signal = generate_test_signal(frequency=1000.0, duration=0.5, with_noise=True)
        logger.info(f"   Échantillons: {len(signal)}")
        logger.info(f"   Fréquence: 1000 Hz")
        logger.info(f"   Durée: 0.5 s")

        # 2. Créer le processeur FFT
        logger.info("\n2. Création du processeur FFT...")
        processor = create_fft_processor(sampling_rate=48000, fft_size=1024)
        logger.info(f"   Sampling rate: {processor.sampling_rate} Hz")
        logger.info(f"   FFT size: {processor.fft_size}")

        # 3. Calculer la FFT
        logger.info("\n3. Calcul de la FFT réelle...")
        result = processor.compute_fft(signal, window='hann')

        logger.info(f"   ✅ FFT calculée avec scipy.fft")
        logger.info(f"   - Taille spectre: {len(result.frequency_hz)} points")
        logger.info(f"   - Pics détectés: {len(result.peaks)}")

        if len(result.peaks) > 0:
            logger.info(f"   - Fréquence max: {result.frequency_hz[np.argmax(result.amplitude)]:.1f} Hz")
            logger.info(f"   - Amplitude max: {np.max(result.amplitude):.3f}")

            # Afficher les principaux pics
            logger.info("\n   Principaux pics détectés:")
            for i in range(min(3, len(result.peak_frequencies))):
                freq = result.peak_frequencies[i]
                amp = result.peak_amplitudes[i]
                logger.info(f"   - Pic {i+1}: {freq:.1f} Hz (amp: {amp:.3f})")

        # 4. Analyse de bande
        logger.info("\n4. Analyse de bande spécifique...")
        band_analysis = processor.analyze_frequency_band(signal, 900, 1100)

        if not band_analysis['empty']:
            logger.info(f"   Bande: {band_analysis['band'][0]}-{band_analysis['band'][1]} Hz")
            logger.info(f"   - Puissance totale: {band_analysis['total_power']:.3f}")
            logger.info(f"   - Amplitude moyenne: {band_analysis['avg_amplitude']:.3f}")
            logger.info(f"   - Niveau de bruit: {band_analysis['noise_floor']:.3f}")

        # 5. Comparaison avec plusieurs fenêtres
        logger.info("\n5. Comparaison avec plusieurs fenêtres...")
        windows = ['hann', 'hamming', 'blackman']
        results_multi = processor.compute_multiple_windows(signal, windows)

        for result_window, window in zip(results_multi, windows):
            logger.info(f"   - Fenêtre {window}: {len(result_window.peaks)} pics")

        logger.info("\n✅ DÉMO FFTRealProcessor terminée")
        return True

    except Exception as e:
        logger.error(f"❌ Erreur démo FFT: {e}")
        import traceback
        traceback.print_exc()
        return False


async def demo_signal_detector():
    """
    Démonstration du SignalDetector
    """
    logger.info("\n" + "=" * 60)
    logger.info("DÉMO 3: SignalDetector - Détection avancée de signaux")
    logger.info("=" * 60)

    try:
        from Flask.sdr.services.signal_detector import (
            SignalDetector, create_signal_detector, SignalType
        )

        # 1. Générer un spectre de test
        logger.info("1. Génération d'un spectre de test...")
        sampling_rate = 48000
        n_points = 1024
        frequency_hz = np.linspace(0, sampling_rate/2, n_points // 2)

        # Créer un spectre avec plusieurs pics
        amplitude = np.random.randn(n_points // 2) * 2.0

        # Ajouter 3 signaux avec différentes caractéristiques
        idx_1000 = np.argmin(np.abs(frequency_hz - 1000))
        amplitude[idx_1000-10:idx_1000+10] = 50.0

        idx_5000 = np.argmin(np.abs(frequency_hz - 5000))
        amplitude[idx_5000-20:idx_5000+20] = 30.0

        idx_15000 = np.argmin(np.abs(frequency_hz - 15000))
        amplitude[idx_15000-5:idx_15000+5] = 15.0

        logger.info(f"   Spectre généré: {len(amplitude)} points")
        logger.info(f"   Fréquences: {frequency_hz[0]:.0f}-{frequency_hz[-1]:.0f} Hz")

        # 2. Créer le détecteur
        logger.info("\n2. Création du détecteur de signaux...")
        detector = create_signal_detector(sampling_rate=sampling_rate)

        # 3. Analyser le spectre
        logger.info("\n3. Analyse du spectre...")
        analysis = detector.analyze_spectrum(amplitude, frequency_hz)

        logger.info(f"   ✅ Analyse complétée")
        logger.info(f"   - Niveau de bruit: {analysis.noise_floor:.2f}")
        logger.info(f"   - Plage dynamique: {analysis.dynamic_range:.2f} dB")
        logger.info(f"   - Puissance totale: {analysis.total_power:.2f}")
        logger.info(f"   - Signaux détectés: {len(analysis.detected_signals)}")

        # 4. Afficher les signaux détectés
        if len(analysis.detected_signals) > 0:
            logger.info("\n   Signaux détectés:")
            for i, signal in enumerate(analysis.detected_signals):
                logger.info(f"   - Signal {i+1}:")
                logger.info(f"     Fréquence: {signal.frequency_hz:.1f} Hz")
                logger.info(f"     Amplitude: {signal.amplitude:.2f}")
                logger.info(f"     Bande: {signal.bandwidth_hz:.1f} Hz")
                logger.info(f"     Type: {signal.signal_type.value}")
                logger.info(f"     Confiance: {signal.confidence:.2f}")

        # 5. Surveillance d'activité
        logger.info("\n4. Surveillance d'activité...")
        metrics = detector.monitor_activity(amplitude, frequency_hz)

        logger.info(f"   - Niveau d'activité: {metrics['activity_level']}")
        logger.info(f"   - Nombre de signaux: {metrics['signal_count']}")
        logger.info(f"   - SNR moyen: {metrics['avg_snr']:.2f} dB")

        logger.info("\n✅ DÉMO SignalDetector terminée")
        return True

    except Exception as e:
        logger.error(f"❌ Erreur démo détecteur: {e}")
        import traceback
        traceback.print_exc()
        return False


async def demo_spectrum_analyzer_real():
    """
    Démonstration du SpectrumAnalyzerReal (mode fallback)
    """
    logger.info("\n" + "=" * 60)
    logger.info("DÉMO 4: SpectrumAnalyzerReal - Analyse complète")
    logger.info("=" * 60)

    try:
        from Flask.sdr.services.spectrum_analyzer_real import (
            SpectrumAnalyzerReal, create_spectrum_analyzer_real
        )

        # 1. Créer l'analyseur
        logger.info("1. Création de l'analyseur spectral réel...")
        analyzer = create_spectrum_analyzer_real(use_websocket=True)

        logger.info(f"   WebSocket activé: {analyzer.use_websocket}")
        logger.info(f"   Sampling rate: {analyzer.sampling_rate} Hz")
        logger.info(f"   FFT size: {analyzer.fft_size}")

        # 2. Tester la disponibilité du serveur
        logger.info("\n2. Test disponibilité du serveur OpenWebRX...")
        test_result = await analyzer.test_server_availability()

        logger.info(f"   Serveur: {test_result.get('server', 'N/A')}")
        logger.info(f"   HTTP test: {'✅ OK' if test_result.get('http_test') else '⚠️  ÉCHEC'}")
        logger.info(f"   FFT test: {'✅ OK' if test_result.get('fft_test') else '⚠️  ÉCHEC'}")

        # 3. Analyser une fréquence (en mode fallback si nécessaire)
        logger.info("\n3. Analyse spectrale d'une fréquence...")
        frequency_hz = 1000000  # 1 MHz

        result = await analyzer.analyze_frequency_real(frequency_hz, duration=2.0)

        if result:
            logger.info(f"   ✅ Analyse complétée!")
            logger.info(f"   - Serveur: {result.server_info['name']}")
            logger.info(f"   - Signaux détectés: {len(result.detected_signals)}")
            logger.info(f"   - Niveau d'activité: {result.activity_level}")
            logger.info(f"   - Niveau de bruit: {result.noise_floor:.2f}")
            logger.info(f"   - Plage dynamique: {result.dynamic_range:.2f} dB")

            if result.detected_signals:
                logger.info("\n   Signaux détectés:")
                for i, signal in enumerate(result.detected_signals[:3]):
                    logger.info(f"   - {i+1}. {signal['frequency_hz']:.0f} Hz - {signal['signal_type']} (confiance: {signal['confidence']:.2f})")
        else:
            logger.info("   ⚠️  Échec de l'analyse (mode fallback activé)")

        # 4. Obtenir le spectre temps réel formaté
        logger.info("\n4. Formatage pour UI...")
        realtime = await analyzer.get_realtime_spectrum(frequency_hz)

        if realtime:
            logger.info(f"   ✅ Spectre formaté prêt pour UI")
            logger.info(f"   - Échantillons FFT: {len(realtime['fft_bins'])}")
            logger.info(f"   - Signaux: {len(realtime['detected_signals'])}")
            logger.info(f"   - Niveau d'activité: {realtime['activity_level']}")

        logger.info("\n✅ DÉMO SpectrumAnalyzerReal terminée")
        return True

    except Exception as e:
        logger.error(f"❌ Erreur démo SpectrumAnalyzerReal: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """
    Exécute toutes les démonstrations
    """
    logger.info("\n" + "=" * 60)
    logger.info("DÉMONSTRATION DES NOUVEAUX SERVICES SDR RÉELS")
    logger.info("=" * 60)
    logger.info("")

    results = []

    # DÉMO 1: WebSDRClient
    logger.info("TÉLÉCHARGEMENT: WebSDRClient - Connexion WebSocket")
    result1 = await demo_websocket_client()
    results.append(("WebSDRClient", result1))

    # DÉMO 2: FFTRealProcessor
    logger.info("\nTÉLÉCHARGEMENT: FFTRealProcessor - Calcul FFT réel")
    result2 = await demo_fft_processor()
    results.append(("FFTRealProcessor", result2))

    # DÉMO 3: SignalDetector
    logger.info("\nTÉLÉCHARGEMENT: SignalDetector - Détection de signaux")
    result3 = await demo_signal_detector()
    results.append(("SignalDetector", result3))

    # DÉMO 4: SpectrumAnalyzerReal
    logger.info("\nTÉLÉCHARGEMENT: SpectrumAnalyzerReal - Analyse complète")
    result4 = await demo_spectrum_analyzer_real()
    results.append(("SpectrumAnalyzerReal", result4))

    # RÉSUMÉ
    logger.info("\n" + "=" * 60)
    logger.info("RÉSUMÉ DES DÉMONSTRATIONS")
    logger.info("=" * 60)

    success_count = 0
    for name, success in results:
        status = "✅ OK" if success else "❌ ÉCHEC"
        logger.info(f"{name:30s} {status}")
        if success:
            success_count += 1

    logger.info("-" * 60)
    logger.info(f"Total: {success_count}/{len(results)} démonstrations réussies")

    if success_count == len(results):
        logger.info("\n✅ TOUS LES NOUVEAUX SERVICES SONT FONCTIONNELS")
    else:
        logger.info("\n⚠️  CERTAINS SERVICES ONT DES LIMITES")

    logger.info("=" * 60)

    return success_count == len(results)


if __name__ == "__main__":
    # Exécuter la démo
    try:
        success = asyncio.run(main())
        exit(0 if success else 1)
    except KeyboardInterrupt:
        logger.info("\n⚠️  Démo interrompue par l'utilisateur")
        exit(0)