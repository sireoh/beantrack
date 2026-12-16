<!-- A TMDB Discover title: SearchCard's layout, with genres in place of the IMDb line. -->
<script lang="ts">
	import type { DiscoverItem, MediaType } from '$lib/api/types';
	import { api } from '$lib/api/client';
	import { imdbUrl, tmdbPosterUrl } from '$lib/config';
	import { genreNames } from '$lib/genres';
	import { showError, showToast } from '$lib/stores/toasts';
	import DiscoverAdd from './DiscoverAdd.svelte';
	import MediaCard from './MediaCard.svelte';

	let {
		type,
		item,
		inList,
		vertical = false
	}: { type: MediaType; item: DiscoverItem; inList: boolean; vertical?: boolean } = $props();

	const genres = $derived(genreNames(type, item.genre_ids));

	async function openImdb() {
		const tab = window.open('about:blank', '_blank');
		if (!tab) {
			showToast('Allow pop-ups to open IMDb in a new tab');
			return;
		}
		tab.opener = null;
		try {
			const { imdb } = await api.discoverExternalIds(type, item.tmdb_id);
			tab.location.replace(imdbUrl(imdb));
		} catch (error) {
			tab.close();
			showError(error);
		}
	}
</script>

<MediaCard
	imdb={item.imdb}
	title={item.title}
	year={item.date?.slice(0, 4) || null}
	image={tmdbPosterUrl(item.poster_path)}
	score={item.score}
	showScore={item.score !== null}
	{vertical}
	onDiscoverClick={openImdb}
>
	{#snippet details()}{genres}{/snippet}
	{#snippet action()}<DiscoverAdd {type} {item} {inList} />{/snippet}
</MediaCard>
