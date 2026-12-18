from flask import render_template, redirect, url_for, flash, request, g, send_file, current_app, session, jsonify
from flask_login import login_required, current_user
import zipfile
import io
import json
import os
import subprocess
from datetime import datetime
from . import marketing_bp
from .forms import MarketingPostForm
from app.integrations.facebook import get_facebook_service
from app.core.extensions import csrf, db
from app.core.models import FacebookPost, MediaContent, ScheduledPost, Banner, PartInventory, Unit
# from . import chunk_upload  <-- causing circular import if chunk_upload imports blueprint
import app.modules.marketing.chunk_upload as chunk_upload


def generate_video_thumbnail(video_path, output_path, frame='0'):
    """
    Generate a thumbnail for a video file.
    Falls back to creating a simple placeholder if ImageMagick fails.

    Args:
        video_path: Path to the video file
        output_path: Path to save the thumbnail
        frame: Frame number to extract (default: 0 = first frame)

    Returns:
        True if successful, False otherwise (will use video URL as fallback)
    """
    try:
        # Try to use ImageMagick's convert command to extract first frame
        cmd = [
            'convert',
            f'{video_path}[{frame}]',  # Extract specific frame
            '-quality', '80',            # JPEG quality
            '-resize', '400x300',        # Resize to standard thumbnail size
            output_path
        ]

        # Run convert with stderr/stdout suppressed
        result = subprocess.run(cmd, capture_output=True, timeout=30)

        if result.returncode == 0 and os.path.exists(output_path):
            return True
        else:
            # ImageMagick failed, try creating a simple placeholder
            current_app.logger.info("ImageMagick failed, creating placeholder thumbnail")
            try:
                # Create a simple solid color placeholder image (400x300, dark gray)
                from PIL import Image
                placeholder = Image.new('RGB', (400, 300), color='#2d2d2d')
                placeholder.save(output_path, 'JPEG', quality=80)
                return os.path.exists(output_path)
            except:
                # PIL not available or error, return False to use video URL as fallback
                return False
    except Exception as e:
        current_app.logger.warning(f"Video thumbnail generation error: {str(e)}")
        return False

@marketing_bp.route('/marketing', methods=['GET', 'POST'], strict_slashes=False)
@login_required
def index():
    """Redirect to the universal media management page"""
    return redirect(url_for('marketing.media'))


# Keep old Facebook-only route for backward compatibility (if needed)
@marketing_bp.route('/marketing/facebook', methods=['GET', 'POST'])
@login_required
def facebook_posting():
    # Check if exempt decorator works inside function? No, must be outside.
    # But I can't import csrf at top level easily due to circular imports?
    # app/core/extensions.py has csrf.
    # Let's import at top of file.
    from werkzeug.utils import secure_filename
    import json
    import traceback

    import sys

    try:
        org = g.current_org

        # Check if Facebook module is authorized for this organization
        if not org.modules.get('facebook'):
            flash('The Marketing module is not enabled for your account. Please contact support to activate this feature.', 'warning')
            return redirect(url_for('main.index'))

        form = MarketingPostForm()
        
        # Load Manufacturer Specials
        specials = {}
        try:
            specials_path = os.path.join(current_app.root_path, 'core', 'data', 'manufacturer_specials.json')
            if os.path.exists(specials_path):
                with open(specials_path, 'r') as f:
                    specials = json.load(f)
        except Exception as e:
            current_app.logger.error(f"Error loading specials: {str(e)}")

        if form.validate_on_submit():
            print("DEBUG: Form validated", file=sys.stderr)
            # Check if Facebook is configured
            fb_service = get_facebook_service(org)
            if not fb_service:
                flash('Facebook is not configured. Please add your Page ID and Access Token in Settings.', 'warning')
                return redirect(url_for('marketing.index'))
            
            # Prepare post content
            title = form.title.data
            content = form.content.data
            message = f"{title}\n\n{content}"
            
            # Handle media upload if provided (image or video)
            media_url = None
            is_video = False

            # Check if PDF image URL was provided (from PDF upload)
            pdf_image_url = request.form.get('pdf_image_url')
            if pdf_image_url:
                media_url = pdf_image_url
                is_video = False
                print(f"DEBUG: Using PDF image URL: {media_url}", file=sys.stderr)
            elif form.image.data:
                try:
                    print("DEBUG: Processing file upload", file=sys.stderr)
                    f = form.image.data
                    filename = secure_filename(f.filename)
                    print(f"DEBUG: Filename: {filename}", file=sys.stderr)
                    
                    # Detect file type
                    ext = os.path.splitext(filename)[1].lower()
                    video_extensions = ['.mp4', '.mov', '.avi', '.wmv', '.flv', '.mkv']
                    is_video = ext in video_extensions
                    print(f"DEBUG: Is video: {is_video}", file=sys.stderr)
                    
                    # Save to static/uploads/marketing/{org_id}/
                    upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'marketing', str(org.id))
                    os.makedirs(upload_dir, exist_ok=True)
                    
                    # Make unique filename
                    import uuid
                    unique_filename = f"{uuid.uuid4().hex}{ext}"
                    file_path = os.path.join(upload_dir, unique_filename)
                    print(f"DEBUG: Saving to {file_path}", file=sys.stderr)
                    f.save(file_path)
                    print("DEBUG: File saved", file=sys.stderr)
                    
                    # Construct relative URL for internal use
                    media_url = f"/static/uploads/marketing/{org.id}/{unique_filename}"
                    print(f"DEBUG: Media URL: {media_url}", file=sys.stderr)
                        
                except Exception as e:
                    print(f"DEBUG: Error uploading file: {str(e)}", file=sys.stderr)
                    traceback.print_exc(file=sys.stderr)
                    flash(f'Error uploading file: {str(e)}', 'danger')
                    return redirect(url_for('marketing.index'))
            
            # Post to Facebook
            if media_url and is_video:
                # Video uploads are slow, process in background
                from app.tasks.marketing import post_video_task

                # Create FacebookPost record to track status
                fb_post = FacebookPost(
                    organization_id=org.id,
                    user_id=current_user.id,
                    title=title,
                    message=message,
                    media_type='video',
                    media_url=media_url,
                    status='pending'
                )
                db.session.add(fb_post)
                db.session.commit()

                post_video_task.delay(org.id, message, media_url, title, fb_post.id)
                flash(f'Video "{title}" is being processed and uploaded to Facebook in the background. Check your Facebook page shortly.', 'info')
                
            elif media_url: # Photo
                 # Photos are fast enough handling synchronously for immediate feedback
                 # (Or should we make this async too? For now keep sync as it wasn't broken)
                 success, post_id, error = fb_service.post_photo(message, media_url)
                 if success:
                     flash(f'Successfully posted photo to Facebook! Post ID: {post_id}', 'success')
                 else:
                     flash(f'Failed to post photo: {error}', 'danger')
            else: # Text
                 success, post_id, error = fb_service.post_text(message)
                 if success:
                     flash(f'Successfully posted text to Facebook! Post ID: {post_id}', 'success')
                 else:
                     flash(f'Failed to post text: {error}', 'danger')
            
            return redirect(url_for('marketing.index'))

        # Get recent posts for the sidebar widget (last 10)
        recent_posts = FacebookPost.query.filter_by(organization_id=org.id).order_by(FacebookPost.created_at.desc()).limit(10).all()

        # Check if Facebook is connected
        fb_connected = bool(org.facebook_page_id and org.facebook_access_token)

        return render_template('marketing/index.html', form=form, specials=specials, recent_posts=recent_posts, fb_connected=fb_connected)

    except Exception as e:
        print(f"CRASH in marketing.index: {str(e)}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        flash(f'Internal Error: {str(e)}', 'danger')
        return redirect(url_for('marketing.dashboard'))

@marketing_bp.route('/marketing/parse-pdf', methods=['POST'])
@login_required
@csrf.exempt
def parse_pdf():
    """Parse uploaded PDF and return suggested post content"""
    try:
        if 'pdf' not in request.files:
            return jsonify({'error': 'No PDF file provided'}), 400

        pdf_file = request.files['pdf']
        if pdf_file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        if not pdf_file.filename.lower().endswith('.pdf'):
            return jsonify({'error': 'File must be a PDF'}), 400

        org = g.current_org
        if not org:
            return jsonify({'error': 'Organization not found'}), 400

        # Check if Facebook module is authorized
        if not org.modules.get('facebook'):
            return jsonify({'error': 'Marketing module not enabled'}), 403

        # Save PDF temporarily
        from werkzeug.utils import secure_filename
        import tempfile
        import uuid

        temp_dir = tempfile.gettempdir()
        temp_pdf_path = os.path.join(temp_dir, f"{uuid.uuid4()}_{secure_filename(pdf_file.filename)}")
        pdf_file.save(temp_pdf_path)

        # Parse the PDF
        from app.modules.marketing.pdf_parser_v2 import parse_marketing_pdf
        result = parse_marketing_pdf(temp_pdf_path)

        # Move the generated image to the uploads folder
        if result.get('image_path'):
            upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'marketing', str(org.id))
            os.makedirs(upload_dir, exist_ok=True)

            unique_filename = f"{uuid.uuid4().hex[:16]}_{secure_filename(pdf_file.filename)}.jpg"
            final_image_path = os.path.join(upload_dir, unique_filename)

            # Move the image
            import shutil
            shutil.move(result['image_path'], final_image_path)

            # Construct relative URL
            image_url = f"/static/uploads/marketing/{org.id}/{unique_filename}"

            result['image_url'] = image_url

        # Clean up temp PDF
        try:
            os.remove(temp_pdf_path)
        except:
            pass

        return jsonify(result), 200

    except Exception as e:
        current_app.logger.exception(f"Error parsing PDF: {e}")
        return jsonify({'error': str(e)}), 500

def _marketing_enabled():
    """These endpoints back the /marketing/media page, which is gated on
    modules.marketing - they had no gate of their own (reachable directly
    even with the page hidden), so check it here too."""
    org = g.current_org
    return bool(org and org.modules.get('marketing'))


@marketing_bp.route('/marketing/init-chunk-upload', methods=['POST'])
@login_required
@csrf.exempt
def init_chunk_upload():
    """Initialize chunked upload session"""
    if not _marketing_enabled():
        return jsonify({'error': 'Marketing module not enabled'}), 403
    return chunk_upload.init_chunk_upload()

@marketing_bp.route('/marketing/upload-chunk', methods=['POST'])
@login_required
@csrf.exempt
def upload_chunk():
    """Upload individual chunk"""
    if not _marketing_enabled():
        return jsonify({'error': 'Marketing module not enabled'}), 403
    return chunk_upload.upload_chunk()

@marketing_bp.route('/marketing/complete-chunk-upload', methods=['POST'])
@login_required
@csrf.exempt
def complete_chunk_upload():
    """Complete chunked upload and create MediaContent record"""
    if not _marketing_enabled():
        return jsonify({'error': 'Marketing module not enabled'}), 403
    try:
        # Handle both JSON and FormData requests
        if request.is_json:
            upload_id = request.json.get('uploadId')
            title = request.json.get('title')
            description = request.json.get('content')
            link_url = request.json.get('link_url')
            post_to_facebook = request.json.get('post_to_facebook', False)
            post_to_instagram = request.json.get('post_to_instagram', False)
            post_to_banner = request.json.get('post_to_banner', False)
            thumbnail_file = None
        else:
            # FormData request (includes thumbnail file)
            upload_id = request.form.get('uploadId')
            title = request.form.get('title')
            description = request.form.get('content')
            link_url = request.form.get('link_url')
            post_to_facebook = request.form.get('post_to_facebook') == 'true'
            post_to_instagram = request.form.get('post_to_instagram') == 'true'
            post_to_banner = request.form.get('post_to_banner') == 'true'
            thumbnail_file = request.files.get('thumbnail')
            scheduled_date = request.form.get('scheduled_date')
            scheduled_time = request.form.get('scheduled_time')

        # Parse scheduled date/time if provided
        scheduled_post_time = None
        schedule_mode = request.form.get('schedule_mode') if request.form else request.json.get('schedule_mode', 'now')

        if request.is_json:
            scheduled_date = request.json.get('scheduled_date')
            scheduled_time = request.json.get('scheduled_time')
        else:
            scheduled_date = request.form.get('scheduled_date')
            scheduled_time = request.form.get('scheduled_time')

        if schedule_mode == 'scheduled' and scheduled_date and scheduled_time:
            try:
                scheduled_post_time = datetime.strptime(f"{scheduled_date} {scheduled_time}", '%Y-%m-%d %H:%M')
            except ValueError:
                current_app.logger.warning(f"Invalid scheduled date/time format: {scheduled_date} {scheduled_time}")
                scheduled_post_time = None

        # Debug logging
        current_app.logger.info(f"Complete chunk upload - title: {title}, post_to_facebook: {post_to_facebook}, post_to_instagram: {post_to_instagram}, post_to_banner: {post_to_banner}, scheduled_post_time: {scheduled_post_time}")

        org = g.current_org
        if not org:
            return jsonify({'error': 'Organization not found'}), 400

        # Facebook/Instagram posting is a separate module from the banner/
        # media page itself - don't let a direct POST here request it unless
        # both the module and an actual connection are in place, matching
        # media()'s own fb_configured check.
        fb_configured = bool(org.modules.get('facebook') and org.facebook_page_id and org.facebook_access_token)
        if not fb_configured:
            post_to_facebook = False
            post_to_instagram = False

        # Assemble chunks
        unique_filename, file_path = chunk_upload.assemble_chunks(upload_id, org.id)

        # Determine media type based on file extension
        import mimetypes
        mime_type, _ = mimetypes.guess_type(file_path)
        if mime_type and mime_type.startswith('video/'):
            media_type = 'video'
        else:
            media_type = 'image'

        # Construct relative URL
        media_url = f"/static/uploads/media/{org.id}/{unique_filename}"

        # Generate/Use thumbnails for videos
        thumbnail_url = None
        if media_type == 'video':
            try:
                import uuid
                thumbnail_filename = f"{uuid.uuid4().hex}_thumb.jpg"
                upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'media', str(org.id))
                os.makedirs(upload_dir, exist_ok=True)
                thumbnail_path = os.path.join(upload_dir, thumbnail_filename)

                # If thumbnail was provided from frontend (generated client-side), use it
                if thumbnail_file:
                    thumbnail_file.save(thumbnail_path)
                    current_app.logger.info(f"Using client-generated thumbnail for video: {thumbnail_filename}")
                    thumbnail_url_path = thumbnail_filename
                # Otherwise, try to generate thumbnail server-side
                elif generate_video_thumbnail(file_path, thumbnail_path):
                    current_app.logger.info(f"Generated server-side thumbnail for video: {thumbnail_filename}")
                    thumbnail_url_path = thumbnail_filename
                else:
                    # If thumbnail generation failed, use the video URL as fallback
                    current_app.logger.warning("Could not generate thumbnail, using video URL as fallback")
                    thumbnail_url = media_url
                    thumbnail_url_path = None

                # Construct thumbnail URL if thumbnail was created
                if thumbnail_url_path:
                    thumbnail_url = f"/static/uploads/media/{org.id}/{thumbnail_url_path}"

            except Exception as e:
                current_app.logger.warning(f"Video thumbnail processing error: {str(e)} - using video URL as thumbnail fallback")
                # If thumbnail processing fails, fall back to using video URL as thumbnail
                thumbnail_url = media_url

        # Check if at least one destination is selected
        if not (post_to_facebook or post_to_instagram or post_to_banner):
            return jsonify({'error': 'Please select at least one destination'}), 400

        # Determine initial status and whether to post now.
        # 'posting' (not 'posted') when Facebook posting is queued - the task
        # flips it to 'posted'/'failed' once the API call actually returns,
        # so a stuck worker shows up as "stuck", not as a false success.
        if scheduled_post_time:
            initial_status = 'scheduled'
            post_now = False
        elif post_to_facebook:
            initial_status = 'posting'
            post_now = True
        else:
            initial_status = 'posted' if post_to_banner else 'draft'
            post_now = False

        # Create MediaContent record
        media_content = MediaContent(
            organization_id=org.id,
            title=title,
            description=description,
            media_url=media_url,
            thumbnail_url=thumbnail_url,
            media_type=media_type,
            link_url=link_url,
            post_to_facebook=post_to_facebook,
            post_to_instagram=post_to_instagram,
            post_to_banner=post_to_banner,
            scheduled_post_time=scheduled_post_time,
            status=initial_status
        )

        db.session.add(media_content)
        db.session.flush()  # Get the ID without committing

        # Queue tasks for immediate posting
        current_app.logger.info(f"Video upload - post_now={post_now}, post_to_facebook={post_to_facebook}, post_to_instagram={post_to_instagram}")
        if post_now and post_to_facebook:
            from app.tasks.marketing import post_media_task, get_or_create_scheduled_post
            message = f"{media_content.title}"
            if media_content.description:
                message += f"\n\n{media_content.description}"

            # Tracking row Facebook posting was missing before - this is what
            # lets a stuck/failed post actually show up in a query instead of
            # only in worker logs.
            sp = get_or_create_scheduled_post(media_content, 'facebook', datetime.utcnow())
            current_app.logger.info(f"Queueing post_media_task for media_content_id={media_content.id}, org_id={org.id}, media_type={media_type}, scheduled_post_id={sp.id}")
            task_result = post_media_task.delay(
                org.id,
                message,
                media_url,
                media_content.title,
                media_content.id,
                post_to_instagram,
                media_type,
                sp.id
            )
            current_app.logger.info(f"Task queued with result: {task_result}")

        # Create ScheduledPost for banner if selected
        if post_to_banner:
            scheduled_post = ScheduledPost(
                organization_id=org.id,
                media_content_id=media_content.id,
                destination='banner',
                scheduled_time=datetime.utcnow(),
                status='posted'
            )
            db.session.add(scheduled_post)

        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'"{title}" uploaded successfully and queued for posting!',
            'media_id': media_content.id
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@marketing_bp.route('/marketing/history', methods=['GET'])
@login_required
def history():
    """Display post history with status tracking"""
    org = g.current_org

    # Check if Facebook module is authorized
    if not org.modules.get('facebook'):
        flash('The Marketing module is not enabled for your account. Please contact support to activate this feature.', 'warning')
        return redirect(url_for('main.index'))

    posts = FacebookPost.query.filter_by(organization_id=org.id).order_by(FacebookPost.created_at.desc()).limit(50).all()
    return render_template('marketing/history.html', posts=posts)

@marketing_bp.route('/marketing/dashboard', methods=['GET'])
@login_required
def dashboard():
    # --- Dual Dashboard Logic ---
    from app.core.models import Organization, PartInventory, Unit
    from datetime import datetime, timedelta

    # 1. SaaS Command Center (Master Org)
    if g.current_org_id == 1:
        # Fetch Stats
        total_dealers = Organization.query.count()
        active_dealers = Organization.query.filter_by(is_active=True).count()

        # How many dealers have the Point of Sale system switched on.
        tenants = Organization.query.order_by(Organization.id).all()
        pos_enabled_count = sum(
            1 for t in tenants if t.id != 1 and (t.modules or {}).get('pos')
        )

        return render_template('main/saas_dashboard.html',
                             total_dealers=total_dealers,
                             active_dealers=active_dealers,
                             pos_enabled_count=pos_enabled_count,
                             tenants=tenants,
                             now=datetime.utcnow())

    # 2. Marketing Control Center (Dealer Org)
    else:
        org = g.current_org

        # Auto-redirect to onboarding wizard for new dealers
        if not org.onboarding_complete:
            return redirect(url_for('settings.onboarding'))

        # Inventory Stats
        parts_count = PartInventory.query.filter_by(organization_id=org.id).count()
        units_count = Unit.query.filter_by(organization_id=org.id, display_on_web=True).count()

        return render_template('main/dealer_dashboard.html',
                             parts_count=parts_count,
                             units_count=units_count,
                             now=datetime.utcnow())


@marketing_bp.route('/marketing/start-my-plan', methods=['GET', 'POST'])
@login_required
def start_my_plan():
    # Self-service: dealers can only start a plan for their own org, never org 1 (Master).
    if g.current_org_id == 1:
        flash("Not applicable to the master organization.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org = g.current_org

    if request.method == 'POST':
        from app.core.billing_service import activate_subscription, ActivationError
        card_nonce = request.form.get('card_nonce')
        try:
            activate_subscription(
                org,
                card_nonce=card_nonce,
                contact_email=current_user.email or 'billing@bentcrankshaft.com',
                contact_name=f"{current_user.first_name or ''} {current_user.last_name or ''}".strip() or org.name
            )
            flash("Your plan is now active. Thanks for subscribing!", "success")
        except ActivationError as e:
            flash(str(e), "danger")
        return redirect(url_for('marketing.dashboard'))

    return render_template(
        'main/start_my_plan.html',
        org=org,
        SQUARE_ENVIRONMENT=os.environ.get('SQUARE_ENVIRONMENT', 'sandbox'),
        SQUARE_APP_ID=os.environ.get('SQUARE_APP_ID'),
        SQUARE_LOCATION_ID=os.environ.get('SQUARE_LOCATION_ID'),
        start_plan_action_url=url_for('marketing.start_my_plan')
    )


# ====== MEDIA MANAGEMENT ENDPOINTS ======

@marketing_bp.route('/marketing/media', methods=['GET', 'POST'])
@login_required
def media():
    """Unified media management - upload image/video for FB, IG, and/or Website Banner"""
    from datetime import datetime
    from werkzeug.utils import secure_filename
    import uuid

    org = g.current_org
    if not org.modules.get('marketing'):
        flash('Marketing module not enabled.', 'warning')
        return redirect(url_for('main.index'))

    # Facebook/Instagram posting is a separate module from the banner/media
    # page itself - only offer those destinations if it's also on, in
    # addition to actually having a page connected.
    fb_configured = bool(org.modules.get('facebook') and org.facebook_page_id and org.facebook_access_token)

    if request.method == 'POST':
        try:
            # Advertising an existing Part or Whole Good reuses its own
            # inventory photo instead of requiring a fresh upload - these
            # defaults get overridden below by whatever staff actually typed
            # into Title/Description/Click-Through URL.
            source_type = request.form.get('source_type', '').strip()
            source_id = request.form.get('source_id', '').strip()
            default_title = None
            default_description = None
            default_link_url = None

            if source_type in ('part', 'unit') and source_id:
                try:
                    source_id = int(source_id)
                except ValueError:
                    flash('Invalid item selected.', 'danger')
                    return redirect(url_for('marketing.media'))

                if source_type == 'part':
                    item = PartInventory.query.filter_by(id=source_id, organization_id=org.id).first()
                    if not item:
                        flash('That part could not be found.', 'danger')
                        return redirect(url_for('marketing.media'))
                    if not item.image_url:
                        flash(f'"{item.part_number}" has no photo on file yet - add one on the Inventory page first, or upload a file here instead.', 'danger')
                        return redirect(url_for('marketing.media'))
                    media_url = item.image_url
                    default_title = f"{item.part_number} - {item.description}" if item.description else item.part_number
                    default_description = item.description
                    default_link_url = '/parts'
                    regular_price = None  # parts have no public sell price surfaced on an ad; special_price stands alone
                else:
                    item = Unit.query.filter_by(id=source_id, organization_id=org.id).first()
                    if not item:
                        flash('That whole good could not be found.', 'danger')
                        return redirect(url_for('marketing.media'))
                    primary_image = next((i.image_url for i in item.images if i.is_primary), None) or (item.images[0].image_url if item.images else None)
                    if not primary_image:
                        flash(f'"{item.manufacturer} {item.model_number}" has no photo on file yet - add one on its Inventory page first, or upload a file here instead.', 'danger')
                        return redirect(url_for('marketing.media'))
                    media_url = primary_image
                    default_title = f"{item.manufacturer} {item.model_number}".strip()
                    default_description = item.description
                    default_link_url = f"/inventory/{item.id}"
                    regular_price = float(item.price) if item.price is not None else None

                media_type = 'image'
                thumbnail_url = media_url

            else:
                regular_price = None
                media_file = request.files.get('media')
                if not media_file:
                    flash('No file provided.', 'danger')
                    return redirect(url_for('marketing.media'))

                filename = secure_filename(media_file.filename)
                default_title = filename
                ext = os.path.splitext(filename)[1].lower()

                # Validate file type
                video_extensions = ['.mp4', '.mov', '.avi', '.wmv', '.flv', '.mkv', '.webm']
                image_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp']

                if ext in video_extensions:
                    media_type = 'video'
                elif ext in image_extensions:
                    media_type = 'image'
                else:
                    flash(f'Invalid file type: {ext}. Allowed: images (jpg, png, gif, etc) or videos (mp4, mov, avi, etc).', 'danger')
                    return redirect(url_for('marketing.media'))

                # Create upload directory
                upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'media', str(org.id))
                os.makedirs(upload_dir, exist_ok=True)

                unique_filename = f"{uuid.uuid4().hex}{ext}"
                file_path = os.path.join(upload_dir, unique_filename)
                media_file.save(file_path)

                # Construct relative media URL
                media_url = f"/static/uploads/media/{org.id}/{unique_filename}"

                # Generate thumbnails based on media type
                thumbnail_url = None
                if media_type == 'image':
                    # For images, use the original media URL as the thumbnail
                    # This preserves quality when displaying at h-80 in carousel
                    thumbnail_url = media_url
                elif media_type == 'video':
                    # For videos, generate a thumbnail from the first frame
                    try:
                        thumbnail_filename = f"{uuid.uuid4().hex}_thumb.jpg"
                        thumbnail_path = os.path.join(upload_dir, thumbnail_filename)

                        if generate_video_thumbnail(file_path, thumbnail_path):
                            # Construct thumbnail URL
                            if org.slug:
                                thumbnail_url = f"/static/uploads/media/{org.id}/{thumbnail_filename}"
                            else:
                                thumbnail_url = f"/static/uploads/media/{org.id}/{thumbnail_filename}"
                    except Exception as e:
                        current_app.logger.error(f"Failed to generate video thumbnail: {str(e)}")
                        # If thumbnail generation fails, fall back to not having a thumbnail

            # A special/sale price typed in for this ad only - it does not
            # touch the part/unit's own listed price, just gets folded into
            # whichever description actually ends up posted (the auto-filled
            # item description, staff's own edit of it, or blank) so it shows
            # up on both the banner and the Facebook caption.
            final_description = request.form.get('description') or default_description
            special_price_raw = request.form.get('special_price', '').strip()
            if special_price_raw:
                try:
                    special_price = float(special_price_raw)
                except ValueError:
                    flash('Special price must be a number.', 'danger')
                    return redirect(url_for('marketing.media'))
                price_line = f"\U0001F525 Special Price: ${special_price:,.2f}"
                if regular_price:
                    price_line += f" (reg. ${regular_price:,.2f})"
                final_description = f"{price_line}\n\n{final_description}" if final_description else price_line

            # Parse destinations
            post_to_facebook = 'post_to_facebook' in request.form and fb_configured
            post_to_instagram = 'post_to_instagram' in request.form and fb_configured
            post_to_banner = 'post_to_banner' in request.form

            # Check if at least one destination is selected
            if not (post_to_facebook or post_to_instagram or post_to_banner):
                flash('Please select at least one destination.', 'warning')
                return redirect(url_for('marketing.media'))

            # Parse scheduling
            scheduled_post_time = None
            schedule_mode = request.form.get('schedule_mode', 'now')
            if schedule_mode == 'scheduled':
                scheduled_date_str = request.form.get('scheduled_date')
                scheduled_time_str = request.form.get('scheduled_time')
                if scheduled_date_str and scheduled_time_str:
                    try:
                        scheduled_post_time = datetime.strptime(f"{scheduled_date_str} {scheduled_time_str}", '%Y-%m-%d %H:%M')
                    except ValueError:
                        flash('Invalid date/time format.', 'danger')
                        return redirect(url_for('marketing.media'))

            # Determine initial status. 'posting' (not 'posted') when Facebook
            # posting is queued - the task flips it to 'posted'/'failed' once
            # the API call actually returns, so a stuck worker shows up as
            # "stuck", not as a false success.
            if schedule_mode == 'scheduled':
                initial_status = 'scheduled'
                post_now = False
            elif post_to_facebook:
                initial_status = 'posting'
                post_now = True
            else:
                initial_status = 'posted' if post_to_banner else 'draft'
                post_now = False

            # Create MediaContent
            media_content = MediaContent(
                organization_id=org.id,
                title=request.form.get('title') or default_title,
                description=final_description,
                media_url=media_url,
                thumbnail_url=thumbnail_url,
                media_type=media_type,
                link_url=request.form.get('link_url') or default_link_url,
                post_to_facebook=post_to_facebook,
                post_to_instagram=post_to_instagram,
                post_to_banner=post_to_banner,
                scheduled_post_time=scheduled_post_time,
                status=initial_status
            )

            db.session.add(media_content)
            db.session.flush()  # Get the ID without committing

            # Create the Facebook tracking row + queue the post. This is what
            # was missing before: Instagram/Facebook posts had no record at
            # all until the task touched MediaContent, so a stuck worker and
            # a successful post were indistinguishable in the data.
            if post_now and post_to_facebook:
                from app.tasks.marketing import post_media_task, get_or_create_scheduled_post, make_absolute_url
                message = f"{media_content.title}"
                if media_content.description:
                    message += f"\n\n{media_content.description}"
                # A photo post has no separate "link" field like a text-only
                # feed post does - Facebook's Graph API only makes a URL
                # clickable (and shows a preview card) when it's actually in
                # the caption text, same as the existing post_unit() pattern.
                if media_content.link_url:
                    message += f"\n\n🔗 {make_absolute_url(media_content.link_url, org.slug)}"

                sp = get_or_create_scheduled_post(media_content, 'facebook', datetime.utcnow())
                task_result = post_media_task.delay(
                    org.id,
                    message,
                    media_url,
                    media_content.title,
                    media_content.id,
                    post_to_instagram,
                    media_type,
                    sp.id
                )

            # Create ScheduledPost for banner if selected
            if post_to_banner:
                scheduled_post = ScheduledPost(
                    organization_id=org.id,
                    media_content_id=media_content.id,
                    destination='banner',
                    scheduled_time=scheduled_post_time or datetime.utcnow(),
                    status='posted' if not scheduled_post_time else 'pending'
                )
                db.session.add(scheduled_post)

            db.session.commit()

            if schedule_mode == 'scheduled':
                flash(f'Promotion scheduled for {scheduled_post_time.strftime("%b %d, %I:%M %p")}.', 'success')
            else:
                flash('Promotion created successfully.', 'success')

            return redirect(url_for('marketing.media'))

        except Exception as e:
            current_app.logger.exception(f"Media upload failed: {e}")
            flash(f'Upload failed: {str(e)}', 'danger')
            return redirect(url_for('marketing.media'))

    # Fetch all media content
    media_items = MediaContent.query.filter_by(organization_id=org.id).order_by(MediaContent.created_at.desc()).all()

    return render_template('marketing/media.html',
                         media_items=media_items,
                         fb_configured=fb_configured)


@marketing_bp.route('/marketing/media/<int:id>/delete', methods=['POST'])
@login_required
def delete_media(id):
    """Delete a media item"""
    if not _marketing_enabled():
        flash('Marketing module not enabled.', 'warning')
        return redirect(url_for('main.index'))
    media = MediaContent.query.filter_by(id=id, organization_id=g.current_org.id).first_or_404()
    db.session.delete(media)
    db.session.commit()
    flash('Promotion deleted.', 'success')
    return redirect(url_for('marketing.media'))


@marketing_bp.route('/marketing/media/<int:id>/get', methods=['GET'])
@login_required
def get_media_details(id):
    """Get media details for editing"""
    if not _marketing_enabled():
        return jsonify({'error': 'Marketing module not enabled'}), 403
    media = MediaContent.query.filter_by(id=id, organization_id=g.current_org.id).first_or_404()

    return jsonify({
        'id': media.id,
        'title': media.title,
        'description': media.description or '',
        'link_url': media.link_url or '',
        'post_to_facebook': media.post_to_facebook,
        'post_to_instagram': media.post_to_instagram,
        'post_to_banner': media.post_to_banner,
        'status': media.status
    })


@marketing_bp.route('/marketing/media/<int:id>/update', methods=['POST'])
@login_required
def update_media(id):
    """Update media details"""
    if not _marketing_enabled():
        flash('Marketing module not enabled.', 'warning')
        return redirect(url_for('main.index'))
    media = MediaContent.query.filter_by(id=id, organization_id=g.current_org.id).first_or_404()
    org = g.current_org
    fb_configured = bool(org.modules.get('facebook') and org.facebook_page_id and org.facebook_access_token)

    media.title = request.form.get('title') or media.title
    media.description = request.form.get('description')
    media.link_url = request.form.get('link_url')
    media.post_to_facebook = fb_configured and 'post_to_facebook' in request.form
    media.post_to_instagram = fb_configured and 'post_to_instagram' in request.form
    media.post_to_banner = 'post_to_banner' in request.form

    db.session.commit()
    flash('Promotion updated successfully.', 'success')
    return jsonify({'success': True, 'message': 'Promotion updated'})
