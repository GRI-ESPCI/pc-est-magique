"""PC est magique - Envoi des rappels de retour de jeux du Club Jeux.

Conçu pour être appelé tous les jours à 7h30 via cron :
    30 7 * * * cd /home/pc-est-magique/pc-est-magique && ./env/bin/flask script jeux_return_reminders

Ce script peut uniquement être appelé depuis Flask :
  * Soit depuis l'interface en ligne (menu GRI) ;
  * Soit par ligne de commande :
    cd /home/pc-est-magique/pc-est-magique; ./env/bin/flask script jeux_return_reminders.py
"""

from collections import defaultdict
import datetime
import os
import sys

import flask
import flask_babel
from flask_babel import _
import sqlalchemy as sa
from sqlalchemy.orm import selectinload

try:
    from app import db
    from app.models import JeuReservation, Notification, PushSubscription
    from app.routes.gris.routes import _send_push_notifications
    from app.utils import loggers
except ImportError:
    sys.stderr.write(
        "ERREUR - Ce script peut uniquement être appelé depuis Flask :\n"
        "  * Soit depuis l'interface en ligne (menu GRI) ;\n"
        "  * Soit par ligne de commande :\n"
        "    cd /home/pc-est-magique/pc-est-magique; "
        "    ./env/bin/flask script jeux_return_reminders.py\n"
    )
    sys.exit(1)


@loggers.log_exception(reraise=True)
def main() -> None:
    today = datetime.date.today()
    reservations = db.session.scalars(
        sa.select(JeuReservation)
        .options(selectinload(JeuReservation.jeu), selectinload(JeuReservation.pceen))
        .where(
            JeuReservation.cancelled.is_(False),
            JeuReservation.end_date == today,
        )
        .order_by(JeuReservation.id.asc())
    ).all()

    by_pceen: dict[int, list[JeuReservation]] = defaultdict(list)
    for res in reservations:
        if res.jeu and res.pceen:
            by_pceen[res._pceen_id].append(res)

    if not by_pceen:
        print("Aucun jeu à ramener aujourd'hui.")
        return

    vapid_private_key = flask.current_app.config.get("VAPID_PRIVATE_KEY_PATH")
    has_vapid = bool(vapid_private_key and os.path.exists(vapid_private_key))
    mail = flask.current_app.config.get("MAIL_USERNAME") or "gri@espci.fr"
    vapid_claims = {"sub": f"mailto:{mail}"}
    app = flask.current_app._get_current_object()

    for pceen_id, user_res in by_pceen.items():
        pceen = user_res[0].pceen
        game_names = [res.jeu.nom for res in user_res]

        with flask_babel.force_locale(pceen.locale or "fr"):
            if len(game_names) == 1:
                title = str(_("Rappel du club jeux"))
                body = str(_("Pensez à ramener %(nom)s aujourd'hui.", nom=game_names[0]))
            else:
                title = str(_("Rappel du club jeux"))
                body = str(
                    _(
                        "Pensez à ramener vos %(count)d jeux aujourd'hui : %(jeux)s.",
                        count=len(game_names),
                        jeux=", ".join(game_names),
                    )
                )

        url = "/jeux/"
        notif = Notification(
            title=title[:128],
            body=body[:512],
            url=url,
            target_type="pceen",
            pceen_id=pceen_id,
        )
        db.session.add(notif)
        db.session.commit()

        subs = db.session.scalars(
            sa.select(PushSubscription).where(PushSubscription._pceen_id == pceen_id)
        ).all()
        if subs and has_vapid:
            subs_data = [
                {"id": s.id, "endpoint": s.endpoint, "p256dh": s.p256dh, "auth": s.auth}
                for s in subs
            ]
            message = {
                "title": title[:128],
                "body": body[:512],
                "image": "",
                "url": url,
                "quiet": False,
                "id": notif.id,
            }
            _send_push_notifications(app, subs_data, message, vapid_private_key, vapid_claims)

        print(f"{pceen.full_name} : {len(game_names)} jeu(x) ({', '.join(game_names)})")
