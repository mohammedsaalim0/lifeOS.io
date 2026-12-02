from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .forms import GoalsSettingsForm, LifeOSLoginForm, LifeOSRegisterForm
from .models import UserProfile


def login_view(request):
    if request.user.is_authenticated:
        return redirect('core:dashboard')
    form = LifeOSLoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        login(request, form.get_user())
        messages.success(request, 'Welcome back to LifeOS.')
        next_url = request.POST.get('next') or request.GET.get('next') or 'core:dashboard'
        return redirect(next_url)
    return render(request, 'accounts/login.html', {'form': form})


def register_view(request):
    if request.user.is_authenticated:
        return redirect('core:dashboard')
    form = LifeOSRegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        UserProfile.for_user(user)
        login(request, user)
        messages.success(request, 'Your LifeOS workspace is ready!')
        return redirect('core:dashboard')
    return render(request, 'accounts/register.html', {'form': form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, 'You have been signed out.')
    return redirect('accounts:login')


@login_required
def profile_settings_view(request):
    profile = UserProfile.for_user(request.user)
    form = GoalsSettingsForm(request.POST or None, instance=profile)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Personal productivity & nutrition goals updated.')
        return redirect('accounts:settings')
    return render(request, 'accounts/settings.html', {'form': form, 'profile': profile})
