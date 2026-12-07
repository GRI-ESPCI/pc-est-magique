"""PC est magique - Rooms Pages Routes"""

import datetime

import flask
from flask_babel import _

from app import context, db
from app.models import Room, Rental, PermissionScope, PermissionType
from app.routes.rooms import bp, email, forms
from app.utils import helpers, typing


_rooms_initialized = False


@bp.before_app_request
def _lazy_create_rez_rooms() -> None:
    """Create Rezidence rooms if not already present."""
    global _rooms_initialized
    if _rooms_initialized:
        return
    _rooms_initialized = True
    if not db.session.scalars(db.select(Room)).first():
        rooms = Room.create_rez_rooms()
        db.session.add_all(rooms)
        db.session.commit()
        helpers.log_action("Created all rooms")


@bp.route("/register", methods=["GET", "POST"])
@context.intrarez_setup_only
@context.permission_only(PermissionType.read, PermissionScope.intrarez)
def register() -> typing.RouteReturn:
    """Room register page."""
    room = context.g.pceen.current_room
    if room:
        # Already a room: abort
        flask.flash(_("Vous avez déjà une location en cours !"), "warning")
        return helpers.redirect_to_next()

    form = forms.RentalRegistrationForm()
    already_rented = None
    if form.validate_on_submit():
        room = db.session.get(Room, form.room.data)
        room = typing.cast(Room, room)  # type check only
        active_room_rentals = room.current_rentals

        if active_room_rentals and form.submit.data:
            already_rented = room.num
        else:
            # Close all active rentals on this room and create the new one
            today = datetime.date.today()
            old_pceens = []
            for old_rental in active_room_rentals:
                old_rental.end = today  # = not current
                if old_rental.pceen not in old_pceens:
                    old_pceens.append(old_rental.pceen)

            start = form.start.data
            end = form.end.data
            rental = Rental(pceen=context.g.pceen, room=room, start=start, end=end)
            db.session.add(rental)
            db.session.commit()

            for old_pceen in old_pceens:
                helpers.log_action(f"Rented {room!r}, formerly occupied by {old_pceen!r}", warning=True)
                email.send_room_transferred_email(old_pceen)

            helpers.log_action(f"Added {rental!r} for period {start} – {end}")
            helpers.run_script("gen_dhcp.py")  # Update DHCP rules
            flask.flash(_("Chambre enregistrée avec succès !"), "success")
            # OK
            return helpers.redirect_to_next()

    else:
        flask.flash(form.errors, "warning")

    return flask.render_template(
        "rooms/register.html",
        form=form,
        title=_("Nouvelle location"),
        already_rented=already_rented,
    )


@bp.route("/modify", methods=["GET", "POST"])
@context.intrarez_setup_only
@context.permission_only(PermissionType.read, PermissionScope.intrarez)
def modify() -> typing.RouteReturn:
    """Rental modification page."""
    form = forms.RentalModificationForm()
    if form.validate_on_submit():
        rental = context.g.pceen.current_rental
        if rental:
            rental.start = form.start.data
            rental.end = form.end.data
            db.session.commit()
            helpers.log_action(f"Modified {rental!r}: {form.start.data} – {form.end.data}")
            flask.flash(_("Location modifiée avec succès !"), "success")
        else:
            flask.flash(_("Pas de location en cours !"), "danger")
        return helpers.redirect_to_next()

    return flask.render_template("rooms/modify.html", title=_("Mettre à jour ma location"), form=form)


@bp.route("/terminate", methods=["GET", "POST"])
@context.intrarez_setup_only
@context.permission_only(PermissionType.read, PermissionScope.intrarez)
def terminate() -> typing.RouteReturn:
    """Room terminate page."""
    room = context.g.pceen.current_room
    if not room:
        # No current rental: go to register
        return helpers.ensure_safe_redirect(
            "rooms.register",
            doas=context.g.doas,
            next=flask.request.args.get("next"),
        )

    form = forms.RentalTransferForm()
    if form.validate_on_submit():
        active_rentals = context.g.pceen.current_rentals
        for rental in active_rentals:
            rental.end = form.end.data
        db.session.commit()
        for rental in active_rentals:
            helpers.log_action(f"Terminated {rental!r} (end date {form.end.data})")
        if active_rentals:
            helpers.run_script("gen_dhcp.py")  # Update DHCP rules
        return helpers.redirect_to_next()

    return flask.render_template(
        "rooms/terminate.html",
        form=form,
        title=_("Changer de chambre"),
        room=room.num,
        today=datetime.date.today(),
    )
