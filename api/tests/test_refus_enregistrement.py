"""L'appelant refuse l'enregistrement (ASSISTANTE-202).

Ce qui doit être vrai, quel que soit le moteur :
- le refus arrête l'écriture de l'AUDIO, aussitôt : plus un octet après lui ;
- ce qui a été enregistré avant est gardé (la mention a été entendue) ;
- la transcription et le journal de bord continuent ;
- le refus est décidé par le serveur (`llm.run_tool`), qui donne la phrase à dire, et ne
  laisse jamais dire « ce n'est plus enregistré » quand l'arrêt n'a pas eu lieu ;
- un appel sans refus est enregistré comme avant.
"""
import asyncio
import base64
import json

import numpy as np
import pytest

from app import llm
from app.voice import enregistrement


@pytest.fixture(autouse=True)
def enregistrement_actif(tmp_path, monkeypatch):
    monkeypatch.setenv("ENREGISTREMENT_APPELS", "1")
    monkeypatch.setenv("RGPD_MENTION", "1")
    monkeypatch.setenv("ENREGISTREMENT_DIR", str(tmp_path / "enregistrements"))
    yield


def _pcm(n: int = 800, valeur: int = 5000) -> bytes:
    return np.full(n, valeur, dtype="<i2").tobytes()


def _taille(call_id: int, piste: str = "appelant") -> int:
    return enregistrement.chemin(1, call_id, piste).stat().st_size


class _Tenant:
    id = 1
    name = "Essai"
    commandes_actives = False


async def _vider(enr) -> None:
    """Laisse la tâche d'écriture vider sa file."""
    for _ in range(50):
        if enr._file is None or enr._file.empty():
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)


class TestLEnregistreur:
    def test_un_refus_arrete_l_ecriture_et_garde_le_debut(self):
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=501)
            assert await enr.demarrer()
            enr.ecrire("appelant", _pcm())
            enr.ecrire("assistante", _pcm())
            await _vider(enr)
            avant = enr.octets          # le disque n'est vidé qu'à la fermeture
            assert avant == 2 * 800
            statut = await enregistrement.refuser(501)
            assert statut["statut"] == "arrete"
            for _ in range(20):
                enr.ecrire("appelant", _pcm())
                enr.ecrire("assistante", _pcm())
            await _vider(enr)
            await enr.fermer()
            return enr, avant

        enr, avant = asyncio.run(scenario())
        # Aucun octet après le refus, le début est gardé.
        assert _taille(501) == 800
        assert _taille(501, "assistante") == 800
        etat = enr.etat()
        assert etat["raison"] == enregistrement.REFUS
        assert etat["refus_appelant"] == "00:00"
        assert etat["octets"] == avant

    def test_ce_qui_etait_en_attente_avant_le_refus_est_ecrit(self):
        """Le tampon du moteur (jusqu'à dix secondes dans Pipecat) est vidé AVANT l'arrêt :
        la phrase même du refus, dite avant lui, est gardée."""
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=502)
            assert await enr.demarrer()

            async def vider_le_tampon():
                enr.ecrire("appelant", _pcm(1600))

            enr.avant_refus(vider_le_tampon)
            await enregistrement.refuser(502)
            enr.ecrire("appelant", _pcm(1600))   # après le refus : jeté
            await _vider(enr)
            await enr.fermer()

        asyncio.run(scenario())
        assert _taille(502) == 1600

    def test_le_vidage_par_une_tache_de_pipecat_arrive_avant_l_arret(self):
        """Pipecat appelle ses gestionnaires d'événement dans une tâche à part : le vidage
        n'a pas encore écrit quand `stop_recording` rend la main."""
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=503)
            assert await enr.demarrer()

            async def vider_par_une_tache():
                async def gestionnaire():
                    enr.ecrire("appelant", _pcm(1600))
                asyncio.create_task(gestionnaire())

            enr.avant_refus(vider_par_une_tache)
            await enregistrement.refuser(503)
            await _vider(enr)
            await enr.fermer()

        asyncio.run(scenario())
        assert _taille(503) == 1600

    def test_un_vidage_qui_echoue_n_empeche_pas_l_arret(self):
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=504)
            assert await enr.demarrer()

            def casse():
                raise RuntimeError("tampon")

            enr.avant_refus(casse)
            statut = await enregistrement.refuser(504)
            enr.ecrire("appelant", _pcm())
            await _vider(enr)
            await enr.fermer()
            return statut

        assert asyncio.run(scenario())["statut"] == "arrete"
        assert _taille(504) == 0

    def test_un_second_refus_dit_que_c_est_deja_fait(self):
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=505)
            assert await enr.demarrer()
            premier = await enregistrement.refuser(505)
            second = await enregistrement.refuser(505)
            await enr.fermer()
            return premier, second

        premier, second = asyncio.run(scenario())
        assert premier["statut"] == "arrete"
        assert second["statut"] == "arrete"
        assert second["a"] == premier["a"]

    def test_un_appel_non_enregistre_le_dit(self):
        assert asyncio.run(enregistrement.refuser(999))["statut"] == "non_enregistre"
        assert asyncio.run(enregistrement.refuser(None))["statut"] == "non_enregistre"

    def test_un_appel_ferme_n_est_plus_dans_les_appels_en_cours(self):
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=506)
            assert await enr.demarrer()
            await enr.fermer()
            return await enregistrement.refuser(506)

        assert asyncio.run(scenario())["statut"] == "non_enregistre"

    def test_sans_refus_l_appel_est_enregistre_comme_avant(self):
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=507)
            assert await enr.demarrer()
            for _ in range(3):
                enr.ecrire("appelant", _pcm())
            await _vider(enr)
            await enr.fermer()
            return enr

        enr = asyncio.run(scenario())
        assert _taille(507) == 3 * 800
        assert enr.etat()["raison"] is None
        assert "refus_appelant" not in enr.etat()


class TestLeServeurDecide:
    def test_l_outil_existe_pour_les_deux_moteurs(self):
        noms = [o["name"] for o in llm.TOOLS]
        assert "stop_recording" in noms
        from app.voice import live

        assert "stop_recording" in [f["name"] for f in live.outils()]

    def test_run_tool_arrete_l_enregistrement_et_donne_la_phrase(self):
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=511)
            assert await enr.demarrer()
            resultat = await llm.run_tool(_Tenant(), "stop_recording", {}, "+33600000000", 511)
            enr.ecrire("appelant", _pcm())
            await _vider(enr)
            await enr.fermer()
            return resultat

        resultat = json.loads(asyncio.run(scenario()))
        assert resultat["status"] == "recording_stopped"
        assert "C'est noté, la suite de l'appel n'est plus enregistrée." in resultat["consigne"]
        assert _taille(511) == 0

    def test_un_arret_impossible_interdit_de_dire_que_c_est_fait(self, monkeypatch):
        async def en_panne(call_id):
            raise RuntimeError("disque")

        monkeypatch.setattr(enregistrement, "refuser", en_panne)
        resultat = asyncio.run(llm.run_tool(_Tenant(), "stop_recording", {}, None, 512))
        rendu = json.loads(resultat)
        assert rendu.get("error")
        assert "n'est plus enregistrée" not in resultat.replace("’", "'").split("Ne dis PAS")[0]
        assert "take_message" in resultat

    def test_un_appel_qui_n_etait_pas_enregistre(self):
        rendu = json.loads(asyncio.run(llm.run_tool(_Tenant(), "stop_recording", {}, None, 513)))
        assert rendu["status"] == "not_recorded"
        assert "n'est pas enregistré" in rendu["consigne"]

    def test_le_sms_ne_propose_pas_l_outil(self):
        noms = [o["function"]["name"] for o in llm.outils_sms()]
        assert "stop_recording" not in noms and "take_message" in noms

    def test_une_interruption_n_empeche_pas_l_arret(self):
        """Pipecat annule l'outil quand le client coupe la parole : l'arrêt va au bout."""
        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=514)
            assert await enr.demarrer()

            async def vidage_lent():
                await asyncio.sleep(0.05)

            enr.avant_refus(vidage_lent)
            outil = asyncio.create_task(llm.run_tool(_Tenant(), "stop_recording", {}, None, 514))
            await asyncio.sleep(0.01)
            outil.cancel()
            await asyncio.sleep(0.1)
            etat = enr.etat()
            await enr.fermer()
            return etat

        assert asyncio.run(scenario()).get("refus_appelant") == "00:00"

    def test_le_prompt_dit_quand_appeler_l_outil_et_quoi_proposer_s_il_insiste(self):
        texte = llm.REGLE_ENREGISTREMENT
        assert "stop_recording" in texte
        assert "take_message" in texte
        assert "JAMAIS" in texte


class TestGPTLive:
    def _appel(self):
        from app.voice import live

        class _Twilio:
            async def send_text(self, _):
                pass

        return live.Appel(_Twilio(), session=None, stream_sid="MZ", call_sid="CA1",
                          tenant=_Tenant(), caller_number="+33600000000", call_id=521)

    def test_le_refus_vide_le_tampon_puis_arrete(self):
        """GPT-Live garde un cinquième de seconde par piste avant de l'écrire : vidé au
        refus, puis plus rien."""
        async def scenario():
            appel = self._appel()
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=521)
            assert await enr.demarrer()
            appel.brancher_l_enregistreur(enr)
            son = base64.b64encode(b"\x7f" * 800).decode()
            appel._enregistrer("appelant", son)          # en tampon, pas encore écrit
            await appel._executer("stop_recording", {})
            for _ in range(10):
                appel._enregistrer("appelant", son)
            # La transcription, elle, continue.
            appel._noter_fragment("user", {"delta": "Je voudrais réserver.", "start_ms": 9000, "end_ms": 9800})
            appel.vider_les_tampons()
            await _vider(enr)
            await enr.fermer()
            return appel

        appel = asyncio.run(scenario())
        assert _taille(521) == 800
        assert appel.outils_appeles[-1]["nom"] == "stop_recording"
        assert appel.transcription()[-1]["content"] == "Je voudrais réserver."
        journal = appel.journal(appel.enregistreur.etat())
        assert journal["enregistrement"]["refus_appelant"] == "00:00"
        assert journal["compteurs"]["outils"] == 1

    def test_le_cerveau_muet_apres_un_refus_fait_quand_meme_dire_la_verite(self):
        from app.voice import live

        assert "stop_recording" in live._FAIT
        assert "n'est plus enregistrée" in live._FAIT["stop_recording"]

    def test_le_cerveau_muet_apres_le_refus_fait_dire_que_l_audio_est_arrete(self):
        """Le cerveau a appelé l'outil mais n'a pas rendu sa phrase : le client entend que la
        suite n'est plus enregistrée, pas « le travail n'a pas pu être fait »."""
        envoyes = []

        class _Session:
            async def send(self, message):
                envoyes.append(json.loads(message))

        async def scenario():
            appel = self._appel()
            appel.session = _Session()
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=521)
            assert await enr.demarrer()
            appel.brancher_l_enregistreur(enr)

            async def cerveau_muet(durees=None):
                await appel._executer("stop_recording", {})
                return ""

            appel._raisonner = cerveau_muet
            await appel._travail_delegue("d1")
            await enr.fermer()

        asyncio.run(scenario())
        dit = envoyes[-1]["content"]
        assert "la suite de l'appel n'est plus enregistrée" in dit
        assert "n'a pas pu être fait" not in dit

    def test_un_refus_sans_arret_ne_fait_rien_dire(self):
        appel = self._appel()
        appel.outils_appeles.append({"nom": "stop_recording", "arguments": {},
                                     "resultat": json.dumps({"status": "not_recorded"})})
        assert appel._refus_appliques(0) == []

    def test_les_consignes_de_la_voix_le_deleguent(self):
        from app.voice import live

        assert "arrêter l'enregistrement" in live._CONSIGNES_VOIX
        assert "plus\nenregistré" in live._CONSIGNES_VOIX


class TestLePipeline:
    def test_le_vrai_tampon_de_pipecat_est_vide_avant_l_arret(self):
        """Un vrai `AudioBufferProcessor` (gestionnaires lancés en tâche) : ce qu'il gardait
        au moment du refus est écrit, rien d'autre ensuite."""
        from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor

        from app.voice import bot

        async def scenario():
            enr = enregistrement.Enregistreur(tenant_id=1, call_id=531)
            assert await enr.demarrer()
            tampon = AudioBufferProcessor(sample_rate=8000, num_channels=1,
                                          buffer_size=160_000, enable_turn_audio=False)

            @tampon.event_handler("on_track_audio_data")
            async def _sur_audio(buffer, client, assistante, sample_rate, canaux):
                enr.ecrire("appelant", client)
                enr.ecrire("assistante", assistante)

            tampon._recording = True
            tampon._sample_rate = 8000
            tampon._user_audio_buffer.extend(_pcm(1600))
            tampon._bot_audio_buffer.extend(_pcm(1600))
            bot.brancher_le_refus(enr, tampon)
            await enregistrement.refuser(531)
            await _vider(enr)
            await enr.fermer()
            return tampon

        tampon = asyncio.run(scenario())
        assert _taille(531) == 1600
        assert tampon._recording is False


class TestLaFiche:
    def test_la_fiche_dit_que_l_enregistrement_a_ete_interrompu(self):
        from app.admin import presenters

        journal = json.dumps({"enregistrement": {"refus_appelant": "1:07", "raison": "refus_appelant"}})
        vue = presenters.call_view({"id": 1, "journal": journal, "ended_at": "x", "status": "completed"})
        assert vue["enregistrement_refuse"] == "1:07"
        assert presenters.call_view({"id": 2, "ended_at": "x"})["enregistrement_refuse"] is None
