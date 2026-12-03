<script lang="ts">
	import DiscoverCarousel from '$lib/components/DiscoverCarousel.svelte';
	import StatusSelect from '$lib/components/StatusSelect.svelte';
	import { addStatus } from '$lib/stores/search';
</script>

<svelte:head><title>BeanTrack</title></svelte:head>

<div class="flex flex-col gap-8">
	<div class="sticky z-30 -mx-2 mb-6 flex flex-col gap-2 bg-base-100 px-2 py-2 shadow-sm sm:flex-row sm:items-center sm:justify-between top-28 md:top-16">
		<h1 class="text-2xl font-bold">Discover</h1>
		<StatusSelect label="Add as" value={$addStatus} onchange={(status) => addStatus.set(status)} />
	</div>
	<DiscoverCarousel type="tv" heading="Discover TV" href="/discover/tv" />
	<DiscoverCarousel type="movie" heading="Discover Movies" href="/discover/movies" />
</div>